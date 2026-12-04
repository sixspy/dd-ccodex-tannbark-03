"""转鼓负荷服务（tannbark-03）。

职责：
1. 转鼓台账（drum_units）、负荷读数（drum_load_readings）；
2. 负荷率评估与超载报警（drum_overload_alarms）的产生；
3. 超载清除核验（verify_clear_overload）——红灯转绿的唯一合法动作；
4. 事故夹具「超载未清却合闸运转」（fixtures/tb_f03_overload.json）幂等落库；
5. 转鼓页权威投影 drum_page_view：灯色 lamp 与可否合闸 can_close 一律由
   服务端状态计算，前端只许绑定，禁止把未清报警刷成可合闸假绿。

本服务与合闸联锁服务 drum_close_flow 是本单联改的两个主落点。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend import identity, policy

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "fixtures" / "tb_f03_overload.json"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_raw_fixture(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or FIXTURE_PATH).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 夹具落库（本事故只认夹具「超载未清却合闸运转」，不借邻题夹具）
# ---------------------------------------------------------------------------

def load_fixture(conn: sqlite3.Connection, path: str | Path | None = None) -> dict[str, Any]:
    raw = load_raw_fixture(path)

    drum_id: dict[str, int] = {}
    for d in raw.get("drums", []):
        conn.execute(
            """
            INSERT OR IGNORE INTO drum_units
              (drum_code, name, shift, capacity_kg, rated_load_kg,
               current_load_kg, load_pct, switch_state, run_state, status,
               fingerprint, created_at, updated_at, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d["drum_code"], d.get("name", ""), d.get("shift", ""),
                float(d.get("capacity_kg", 0)), float(d.get("rated_load_kg", 0)),
                float(d.get("current_load_kg", 0)), float(d.get("load_pct", 0)),
                d.get("switch_state", "分闸"), d.get("run_state", "停转"),
                "正常", d.get("fingerprint", ""), _now(), _now(), d.get("note", ""),
            ),
        )
        row = conn.execute(
            "SELECT id FROM drum_units WHERE drum_code=?", (d["drum_code"],)
        ).fetchone()
        drum_id[d["drum_code"]] = int(row["id"])

    for r in raw.get("load_readings", []):
        did = drum_id[r["drum_code"]]
        exists = conn.execute(
            "SELECT 1 FROM drum_load_readings WHERE drum_id=? AND sampled_at=? AND load_kg=?",
            (did, r["sampled_at"], float(r["load_kg"])),
        ).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO drum_load_readings
                  (drum_id, load_kg, load_pct, sampled_at, source, note)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    did, float(r["load_kg"]), float(r.get("load_pct", 0)),
                    r["sampled_at"], r.get("source", "负荷采集"), r.get("note", ""),
                ),
            )

    alarm_id: dict[str, int] = {}
    for a in raw.get("overload_alarms", []):
        did = drum_id[a["drum_code"]]
        conn.execute(
            """
            INSERT OR IGNORE INTO drum_overload_alarms
              (alarm_code, drum_id, shift, load_kg, limit_kg, load_pct, level,
               state, raised_at, cleared_at, cleared_by, verify_code, clear_note,
               fingerprint)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                a["alarm_code"], did, a.get("shift", ""),
                float(a.get("load_kg", 0)), float(a.get("limit_kg", 0)),
                float(a.get("load_pct", 0)), a.get("level", "超载"),
                a.get("state", "未清除"), a["raised_at"],
                a.get("cleared_at", ""), a.get("cleared_by", ""),
                a.get("verify_code", ""), a.get("clear_note", ""),
                a.get("fingerprint", ""),
            ),
        )
        row = conn.execute(
            "SELECT id FROM drum_overload_alarms WHERE alarm_code=?", (a["alarm_code"],)
        ).fetchone()
        alarm_id[a["alarm_code"]] = int(row["id"])

    conn.commit()

    drums_view: dict[str, dict[str, Any]] = {}
    for code, did in drum_id.items():
        unit = dict(conn.execute("SELECT * FROM drum_units WHERE id=?", (did,)).fetchone())
        alarm_row = conn.execute(
            """
            SELECT * FROM drum_overload_alarms
            WHERE drum_id=? ORDER BY id DESC LIMIT 1
            """,
            (did,),
        ).fetchone()
        drums_view[code] = {
            **unit,
            "alarm": dict(alarm_row) if alarm_row is not None else None,
        }

    return {
        "case_id": raw.get("case_id", "tannbark-03"),
        "work_order": raw.get("work_order", ""),
        "fixture_name": raw["fixture_name"],
        "accident_fingerprint": raw["accident_fingerprint"],
        "main_chain": raw["main_chain"],
        "chosen_path": raw.get("chosen_path", "甲"),
        "lock_name": raw.get("lock_name", policy.OVERLOAD_LOCK_NAME),
        "drum_ids": drum_id,
        "alarm_ids": alarm_id,
        "drums": drums_view,
        "raw": raw,
    }


# ---------------------------------------------------------------------------
# 查询与投影
# ---------------------------------------------------------------------------

def resolve_drum(
    conn: sqlite3.Connection,
    *,
    drum_code: str | None = None,
    drum_id: int | None = None,
) -> sqlite3.Row:
    if drum_id is not None:
        row = conn.execute("SELECT * FROM drum_units WHERE id=?", (int(drum_id),)).fetchone()
    elif drum_code:
        row = conn.execute(
            "SELECT * FROM drum_units WHERE drum_code=?", (str(drum_code).strip(),)
        ).fetchone()
    else:
        raise policy.RuleError("须指定转鼓编号或 id")
    if row is None:
        raise policy.RuleError("转鼓不存在")
    return row


def active_alarm(conn: sqlite3.Connection, drum_id: int) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM drum_overload_alarms
        WHERE drum_id=? AND state='未清除'
        ORDER BY id DESC LIMIT 1
        """,
        (int(drum_id),),
    ).fetchone()


def list_alarms(conn: sqlite3.Connection, drum_id: int) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM drum_overload_alarms WHERE drum_id=? ORDER BY id DESC",
            (int(drum_id),),
        ).fetchall()
    ]


def list_stamps(conn: sqlite3.Connection, drum_id: int | None = None) -> list[dict]:
    if drum_id is None:
        rows = conn.execute(
            "SELECT * FROM drum_close_stamps ORDER BY id DESC"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM drum_close_stamps WHERE drum_id=? ORDER BY id DESC",
            (int(drum_id),),
        ).fetchall()
    return [dict(r) for r in rows]


def list_readings(conn: sqlite3.Connection, drum_id: int, limit: int = 20) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM drum_load_readings WHERE drum_id=? ORDER BY id DESC LIMIT ?",
            (int(drum_id), int(limit)),
        ).fetchall()
    ]


def drum_page_view(
    conn: sqlite3.Connection,
    *,
    drum_code: str | None = None,
    drum_id: int | None = None,
) -> dict[str, Any]:
    """转鼓页权威投影：灯色与合闸可用性只在这里由状态计算。"""
    d = resolve_drum(conn, drum_code=drum_code, drum_id=drum_id)
    alarm = active_alarm(conn, d["id"])
    stamp = conn.execute(
        "SELECT * FROM drum_close_stamps WHERE drum_id=? ORDER BY id DESC LIMIT 1",
        (d["id"],),
    ).fetchone()
    latest_cleared = conn.execute(
        """
        SELECT * FROM drum_overload_alarms
        WHERE drum_id=? AND state='已清除'
        ORDER BY id DESC LIMIT 1
        """,
        (d["id"],),
    ).fetchone()

    alarm_active = alarm is not None
    if alarm_active:
        lamp = "red"
        lamp_text = "超载报警未清除"
    elif latest_cleared is not None:
        lamp = "green"
        lamp_text = "超载报警已清除"
    else:
        lamp = "green"
        lamp_text = "无超载报警"

    already_closed = (d["switch_state"] or "").strip() == "合闸"
    can_close = (not alarm_active) and (not already_closed)

    return {
        **dict(d),
        "lamp": lamp,
        "lamp_text": lamp_text,
        "alarm_active": alarm_active,
        "can_close": can_close,
        "close_allowed": can_close,
        "close_label": "可合闸" if can_close else "禁合闸",
        "gate": {
            "chain": policy.DRUM_OVERLOAD_CHAIN,
            "chosen_path": policy.DRUM_PATH_CHOSEN,
            "boundary": policy.DRUM_CLOSE_BOUNDARY_JIA,
            "lock_name": policy.OVERLOAD_LOCK_NAME,
            "rule": "超载报警未清除禁合闸运转；核验与正式写入同事务，失败正式栏零新增",
        },
        "overload_lamp": dict(alarm) if alarm is not None else None,
        "close_stamp": dict(stamp) if stamp is not None else None,
        "latest_stamp_code": stamp["stamp_code"] if stamp is not None else None,
        "alarms": list_alarms(conn, d["id"]),
        "stamps": list_stamps(conn, d["id"]),
        "readings": list_readings(conn, d["id"]),
    }


def list_drum_views(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT id FROM drum_units ORDER BY id").fetchall()
    return [drum_page_view(conn, drum_id=r["id"]) for r in rows]


# ---------------------------------------------------------------------------
# 写操作：负荷采集评估 + 超载清除核验
# ---------------------------------------------------------------------------

def record_load(
    conn: sqlite3.Connection,
    user: dict,
    *,
    drum_id: int | None = None,
    drum_code: str | None = None,
    load_kg: float,
    source: str = "人工",
    note: str = "",
) -> dict[str, Any]:
    """登记一次负荷读数；超额定 100% 即产生/刷新未清除超载报警（红灯）。"""
    load = policy.require_positive(load_kg, "负荷(kg)")
    d = resolve_drum(conn, drum_code=drum_code, drum_id=drum_id)
    rated = float(d["rated_load_kg"] or 0)
    if rated <= 0:
        raise policy.RuleError("转鼓额定负荷未登记，无法评估超载")
    pct = round(load / rated * 100.0, 1)
    now = _now()
    conn.execute(
        """
        INSERT INTO drum_load_readings (drum_id, load_kg, load_pct, sampled_at, source, note)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (d["id"], load, pct, now, (source or "人工")[:20], note or ""),
    )
    conn.execute(
        "UPDATE drum_units SET current_load_kg=?, load_pct=?, updated_at=? WHERE id=?",
        (load, pct, now, d["id"]),
    )
    alarm = active_alarm(conn, d["id"])
    if pct > policy.DRUM_OVERLOAD_PCT_LIMIT:
        if alarm is None:
            stamp = datetime.now().strftime("%Y%m%d%H%M%S")
            code = f"ALM-OVL-{d['drum_code']}-{stamp}"
            conn.execute(
                """
                INSERT INTO drum_overload_alarms
                  (alarm_code, drum_id, shift, load_kg, limit_kg, load_pct, level,
                   state, raised_at, fingerprint)
                VALUES (?, ?, ?, ?, ?, ?, '超载', '未清除', ?, ?)
                """,
                (
                    code, d["id"], d["shift"], load, rated, pct, now,
                    "丙班超载报警未清却合闸运转转鼓" if d["shift"] == "丙班" else "",
                ),
            )
        else:
            conn.execute(
                "UPDATE drum_overload_alarms SET load_kg=?, load_pct=? WHERE id=?",
                (load, pct, alarm["id"]),
            )
    conn.commit()
    identity.audit(
        conn, user.get("username", "?"), "转鼓负荷登记",
        f"{d['drum_code']} load={load}kg pct={pct}%",
    )
    return drum_page_view(conn, drum_id=d["id"])


def verify_clear_overload(
    conn: sqlite3.Connection,
    user: dict,
    *,
    alarm_code: str,
    verify_code: str,
    note: str = "",
    drum_id: int | None = None,
) -> dict[str, Any]:
    """超载清除核验：凭核验单号把报警由「未清除」置为「已清除」（红灯灭）。

    这是灯灭的唯一合法入口；合闸事务内还会再复读一次权威状态。
    """
    code = policy.require_text(alarm_code, "超载报警编号")
    verify = policy.require_text(verify_code, "清除核验单号", min_len=2)
    row = conn.execute(
        "SELECT * FROM drum_overload_alarms WHERE alarm_code=?", (code,)
    ).fetchone()
    if row is None:
        raise policy.RuleError(f"超载报警 {code} 不存在")
    if drum_id is not None and int(row["drum_id"]) != int(drum_id):
        raise policy.RuleError("报警与所选转鼓不匹配")
    if row["state"] == "已清除":
        return dict(row)

    now = _now()
    conn.execute(
        """
        UPDATE drum_overload_alarms
        SET state='已清除', cleared_at=?, cleared_by=?, verify_code=?, clear_note=?
        WHERE id=?
        """,
        (now, user.get("display_name", user.get("username", "")), verify, note or "", row["id"]),
    )
    conn.commit()
    identity.audit(
        conn, user.get("username", "?"), "转鼓超载清除核验",
        f"{code} verify={verify} by={user.get('display_name','')}",
    )
    return dict(
        conn.execute(
            "SELECT * FROM drum_overload_alarms WHERE id=?", (row["id"],)
        ).fetchone()
    )
