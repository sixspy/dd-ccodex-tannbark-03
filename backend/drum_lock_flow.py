"""锁争用服务 · 锁名固定「超载合闸锁」（tannbark-03 争用段，另起）。

存储复用 mutex_locks(kind, ref_id) 上的 UNIQUE(kind, ref_id)：
- kind 一律为 policy.OVERLOAD_LOCK_NAME（「超载合闸锁」），ref_id 为转鼓 id；
- 每次抢占使用逐次唯一的 holder 令牌（调用方传入 request_token 或本服务
  生成 secrets 令牌），**不使用**「同 holder  Upsert 覆盖」语义，因此两个
  并发合闸请求不可能同时持有同一把锁——「超载合闸锁双成」在锁层即被拦截；
- 败者把 UNIQUE 冲突翻译成 policy.RuleError（信息含锁名与指纹）；
- 临界区结束必须在 finally 中 release（按 holder 令牌精确删除）。

注意：本服务只管争用互斥；报警闸与正式写入的事务边界在 drum_close_flow
（甲路径），两者不得互相替代。
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timezone

from backend import policy

LOCK_NAME = policy.OVERLOAD_LOCK_NAME


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_holder_token(prefix: str = "drum-close") -> str:
    return f"{prefix}-{secrets.token_hex(10)}"


def acquire_close_lock(
    conn: sqlite3.Connection,
    drum_id: int,
    holder_token: str | None = None,
    *,
    lock_name: str = LOCK_NAME,
) -> str:
    """原子抢占「超载合闸锁」。成功返回本次 holder 令牌；失败抛 RuleError。"""
    token = (holder_token or "").strip() or new_holder_token()
    # 多连接并发时给写锁等待时间，避免 busy 立即失败掩盖 UNIQUE 判定
    conn.execute("PRAGMA busy_timeout = 8000")
    try:
        conn.execute(
            """
            INSERT INTO mutex_locks (kind, ref_id, holder, acquired_at)
            VALUES (?, ?, ?, ?)
            """,
            (lock_name, int(drum_id), token, _now()),
        )
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        row = conn.execute(
            "SELECT holder FROM mutex_locks WHERE kind=? AND ref_id=?",
            (lock_name, int(drum_id)),
        ).fetchone()
        holder = row["holder"] if row is not None else "他人"
        raise policy.RuleError(
            f"超载合闸锁双成被拦截：锁「{lock_name}」已由 {holder} 持有，"
            f"同一转鼓的并发合闸只允许一成一拒"
        ) from exc
    conn.commit()
    return token


def release_close_lock(
    conn: sqlite3.Connection,
    drum_id: int,
    holder_token: str,
    *,
    lock_name: str = LOCK_NAME,
) -> None:
    """按 holder 令牌精确释放；非持有者不会误删他人锁。"""
    conn.execute(
        "DELETE FROM mutex_locks WHERE kind=? AND ref_id=? AND holder=?",
        (lock_name, int(drum_id), holder_token),
    )
    conn.commit()


def list_close_locks(
    conn: sqlite3.Connection, *, lock_name: str = LOCK_NAME
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, kind, ref_id, holder, acquired_at
        FROM mutex_locks WHERE kind=? ORDER BY id DESC
        """,
        (lock_name,),
    ).fetchall()
    return [dict(r) for r in rows]
