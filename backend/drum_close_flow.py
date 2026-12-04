"""合闸联锁服务（tannbark-03）· 本单唯一落库口径：甲路径。

正确性口径（写死在取舍段，禁止与乙路径混用）：
  甲：超载清除核验与正式合闸写入在**同一事务**落库。
      事务内先 SELECT 转鼓与「未清除」报警的权威状态 → policy.drum_close_gate
      判定 → 插入正式合闸栏 drum_close_stamps → 更新 drum_units 为合闸运转
      → commit。任一环节失败即 rollback，正式栏零新增、转鼓仍分闸停转。

争用另起：进入甲事务前先经 drum_lock_flow 抢锁名「超载合闸锁」
（mutex_locks UNIQUE(kind,ref_id) + 逐次唯一 holder），finally 释放。

明确不实现乙路径（影子合闸匣暂存 / 正式栏升正前零改 / 确认后原子升正）：
本仓不存在 shadow 表与升正接口，测试与交接文书均以甲为准。
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import drum_load_flow, drum_lock_flow, identity, policy


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _stamp_code(drum_code: str) -> str:
    compact = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"CLOSE-F03-{drum_code}-{compact}-{secrets.token_hex(3)}"


def close_drum(
    conn: sqlite3.Connection,
    user: dict,
    *,
    drum_code: str | None = None,
    drum_id: int | None = None,
    channel: str = "转鼓页",
    request_token: str | None = None,
) -> dict[str, Any]:
    """执行正式合闸。报警未清 → RuleError 且正式栏零新增；成功 → 一行正式戳。"""
    drum = drum_load_flow.resolve_drum(conn, drum_code=drum_code, drum_id=drum_id)
    channel = (channel or "转鼓页").strip()[:40] or "转鼓页"

    # 争用段：锁名「超载合闸锁」，败者在锁层即被拒（不会进入事务）
    lock_token = drum_lock_flow.acquire_close_lock(
        conn, int(drum["id"]), holder_token=request_token
    )
    try:
        # ===== 甲路径单一事务：核验 + 正式写入同事务落库 =====
        conn.execute("BEGIN IMMEDIATE")
        try:
            locked = conn.execute(
                "SELECT * FROM drum_units WHERE id=?", (int(drum["id"]),)
            ).fetchone()
            # 仍处「未清除」的报警是闸门唯一阻断条件（事务内权威复读）
            uncleared = conn.execute(
                """
                SELECT * FROM drum_overload_alarms
                WHERE drum_id=? AND state='未清除'
                ORDER BY id DESC LIMIT 1
                """,
                (int(drum["id"]),),
            ).fetchone()
            # 最近一张报警（甲路径下即已完成清除核验的那张）绑定正式戳，留审计链
            latest_alarm = conn.execute(
                """
                SELECT * FROM drum_overload_alarms
                WHERE drum_id=?
                ORDER BY id DESC LIMIT 1
                """,
                (int(drum["id"]),),
            ).fetchone()

            # 策略闸服务：事务内权威核验（不采信页面传入的 green/can_close）
            policy.drum_close_gate(
                alarm_active=uncleared is not None,
                switch_state=locked["switch_state"],
                channel=channel,
            )

            now = _now()
            code = _stamp_code(locked["drum_code"])
            cur = conn.execute(
                """
                INSERT INTO drum_close_stamps
                  (stamp_code, drum_id, alarm_id, lock_name, holder_token,
                   operator, actor_username, channel, boundary, state,
                   requested_at, committed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '正式', ?, ?)
                """,
                (
                    code,
                    int(locked["id"]),
                    latest_alarm["id"] if latest_alarm is not None else None,
                    drum_lock_flow.LOCK_NAME,
                    lock_token,
                    user.get("display_name", ""),
                    user.get("username", ""),
                    channel,
                    policy.DRUM_CLOSE_BOUNDARY_JIA,
                    now,
                    now,
                ),
            )
            stamp_id = int(cur.lastrowid)
            conn.execute(
                """
                UPDATE drum_units
                SET switch_state='合闸', run_state='运转', status='运转中', updated_at=?
                WHERE id=?
                """,
                (now, int(locked["id"])),
            )
            conn.commit()
        except Exception:
            # 甲边界：核验失败或写入异常 → 整体回滚，正式栏零新增
            conn.rollback()
            raise

        # 审计留痕在事务提交之后（审计自身提交，不改变甲边界）
        identity.audit(
            conn,
            user.get("username", "?"),
            "转鼓正式合闸",
            f"{locked['drum_code']} stamp={code} channel={channel} "
            f"boundary={policy.DRUM_CLOSE_BOUNDARY_JIA}",
        )

        stamp = conn.execute(
            "SELECT * FROM drum_close_stamps WHERE id=?", (stamp_id,)
        ).fetchone()
        unit = conn.execute(
            "SELECT * FROM drum_units WHERE id=?", (int(locked["id"]),)
        ).fetchone()
        return {
            "ok": True,
            "stamp": dict(stamp),
            "drum": dict(unit),
            "view": drum_load_flow.drum_page_view(conn, drum_id=int(locked["id"])),
        }
    finally:
        # 无论成功/失败/锁层之后的任何异常，都释放本令牌持有的锁
        drum_lock_flow.release_close_lock(conn, int(drum["id"]), lock_token)
