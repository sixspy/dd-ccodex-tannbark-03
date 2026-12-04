"""tannbark-03 · 甲路径失败测 → 救绿测。

事故指纹（现场）：丙班超载报警未清却合闸运转转鼓
夹具（复现）：  超载未清却合闸运转      —— fixtures/tb_f03_overload.json
主链路：        转鼓超载报警未清除禁合闸运转

甲路径正确性口径（写死，不得与乙混用）：
  超载清除核验与正式合闸写入在同一事务落库；核验失败（报警仍未清）时
  事务回滚，正式合闸栏 drum_close_stamps 零新增。

本文件断言的红灯指纹：「报警未清仍增正式合闸行」。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from backend import drum_close_flow, drum_load_flow, identity
from backend.policy import RuleError

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "fixtures" / "tb_f03_overload.json"

ACCIDENT_FINGERPRINT = "丙班超载报警未清却合闸运转转鼓"
FIXTURE_NAME = "超载未清却合闸运转"
MAIN_CHAIN = "转鼓超载报警未清除禁合闸运转"

ACCIDENT_DRUM = "ZG-BING-03"
ACCIDENT_ALARM = "ALM-OVL-BING-03"


def _stamp_count(conn: sqlite3.Connection, drum_id: int | None = None) -> int:
    if drum_id is None:
        return int(conn.execute("SELECT COUNT(*) FROM drum_close_stamps").fetchone()[0])
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM drum_close_stamps WHERE drum_id=?", (drum_id,)
        ).fetchone()[0]
    )


# ---------------------------------------------------------------------------
# 0. 夹具与事故指纹同窗对读
# ---------------------------------------------------------------------------

def test_fixture_name_matches_accident_fingerprint_same_window(tb_case):
    raw = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert raw["case_id"] == "tannbark-03"
    assert raw["fixture_name"] == FIXTURE_NAME
    assert raw["accident_fingerprint"] == ACCIDENT_FINGERPRINT
    assert raw["main_chain"] == MAIN_CHAIN
    assert raw["lock_name"] == "超载合闸锁"

    case = tb_case["case"]
    assert case["fixture_name"] == FIXTURE_NAME
    assert case["accident_fingerprint"] == ACCIDENT_FINGERPRINT

    drum = case["drums"][ACCIDENT_DRUM]
    assert drum["shift"] == "丙班"
    assert drum["switch_state"] == "分闸"
    assert drum["run_state"] == "停转"
    alarm = drum["alarm"]
    assert alarm["alarm_code"] == ACCIDENT_ALARM
    assert alarm["state"] == "未清除"
    assert float(alarm["load_pct"]) > 100.0
    # 夹具里尚未存在任何正式合闸行
    assert _stamp_count(tb_case["conn"], drum["id"]) == 0


# ---------------------------------------------------------------------------
# 1. 甲侧核心断言：报警未清却合闸 → 必须拒绝，且正式栏零新增
# ---------------------------------------------------------------------------

def test_uncleared_alarm_close_must_not_add_formal_row(tb_case, tanner):
    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][ACCIDENT_DRUM]

    with pytest.raises(RuleError) as exc:
        drum_close_flow.close_drum(
            conn, tanner, drum_code=ACCIDENT_DRUM, channel="转鼓页"
        )
    message = str(exc.value)
    # 拒绝口径必须带上主链路与未清报警事实
    assert "超载" in message
    assert ("未清除" in message or "报警" in message)
    assert MAIN_CHAIN in message

    # 落库边界（可断言）：正式合闸栏零新增
    assert _stamp_count(conn, drum["id"]) == 0
    assert _stamp_count(conn) == 0

    row = conn.execute(
        "SELECT switch_state, run_state FROM drum_units WHERE id=?", (drum["id"],)
    ).fetchone()
    assert row["switch_state"] == "分闸"
    assert row["run_state"] == "停转"


def test_repeated_rejected_closes_keep_formal_column_empty(tb_case, tanner):
    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][ACCIDENT_DRUM]
    for _ in range(3):
        with pytest.raises(RuleError):
            drum_close_flow.close_drum(
                conn, tanner, drum_id=drum["id"], channel="联锁页代合尝试"
            )
    assert _stamp_count(conn, drum["id"]) == 0


def test_interlock_page_channel_cannot_bypass_uncleared_alarm(tb_case, tanner):
    """灯灭前禁借联锁页代合：即便 channel 标为联锁页，同一道闸必须拒绝。"""
    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][ACCIDENT_DRUM]
    with pytest.raises(RuleError) as exc:
        drum_close_flow.close_drum(
            conn, tanner, drum_code=ACCIDENT_DRUM, channel="联锁页"
        )
    assert MAIN_CHAIN in str(exc.value)
    assert _stamp_count(conn, drum["id"]) == 0


# ---------------------------------------------------------------------------
# 2. 甲路径正向：清除核验 + 同事务正式写入，恰好一行正式合闸戳
# ---------------------------------------------------------------------------

def test_clear_verification_then_close_writes_one_formal_stamp(tb_case, tanner):
    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][ACCIDENT_DRUM]

    cleared = drum_load_flow.verify_clear_overload(
        conn,
        tanner,
        alarm_code=ACCIDENT_ALARM,
        verify_code="CLR-F03-BING-03-01",
        note="减载至额定以内，工段长与值班长双人核验",
    )
    assert cleared["state"] == "已清除"
    assert cleared["cleared_by"] == tanner["display_name"]
    assert cleared["verify_code"] == "CLR-F03-BING-03-01"

    result = drum_close_flow.close_drum(
        conn, tanner, drum_code=ACCIDENT_DRUM, channel="转鼓页"
    )
    stamp = result["stamp"]
    assert stamp["state"] == "正式"
    assert stamp["boundary"] == "jia-same-tx"
    assert stamp["lock_name"] == "超载合闸锁"
    assert stamp["alarm_id"] == cleared["id"]

    assert _stamp_count(conn, drum["id"]) == 1
    persisted = conn.execute(
        "SELECT * FROM drum_close_stamps WHERE drum_id=?", (drum["id"],)
    ).fetchone()
    assert persisted["stamp_code"] == stamp["stamp_code"]
    assert persisted["operator"] == tanner["display_name"]

    unit = conn.execute(
        "SELECT switch_state, run_state FROM drum_units WHERE id=?", (drum["id"],)
    ).fetchone()
    assert unit["switch_state"] == "合闸"
    assert unit["run_state"] == "运转"


class _FlakyStampConn:
    """连接代理：仅让正式合闸戳 INSERT 失败，其余行为委托真实连接。

    Python 3.11 的 sqlite3.Connection 是不可变内置类型，不能 monkeypatch
    其 execute；用代理在同一真实连接上注入写入失败，验证甲事务回滚。
    """

    def __init__(self, real: sqlite3.Connection):
        self._real = real

    def execute(self, sql, *args, **kwargs):
        if isinstance(sql, str) and "INSERT INTO drum_close_stamps" in sql:
            raise sqlite3.OperationalError("simulated formal-write failure")
        return self._real.execute(sql, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._real, name)


def test_same_transaction_rollback_when_formal_insert_fails(tb_case, tanner):
    """甲口径的事务边界：核验通过后正式写入若失败，整体回滚，正式栏仍零新增。"""
    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][ACCIDENT_DRUM]
    drum_load_flow.verify_clear_overload(
        conn, tanner, alarm_code=ACCIDENT_ALARM, verify_code="CLR-F03-TX"
    )

    flaky = _FlakyStampConn(conn)
    with pytest.raises(sqlite3.OperationalError):
        drum_close_flow.close_drum(
            flaky, tanner, drum_code=ACCIDENT_DRUM, channel="转鼓页"
        )

    assert _stamp_count(conn, drum["id"]) == 0
    unit = conn.execute(
        "SELECT switch_state, run_state FROM drum_units WHERE id=?", (drum["id"],)
    ).fetchone()
    assert unit["switch_state"] == "分闸"
    assert unit["run_state"] == "停转"
    # 锁已在 finally 释放，未残留持锁行
    lock_n = conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", ("超载合闸锁",)
    ).fetchone()[0]
    assert lock_n == 0


# ---------------------------------------------------------------------------
# 3. HTTP 主闸：API 层同样可断言；只读账号不得写
# ---------------------------------------------------------------------------

def test_http_close_returns_400_chain_and_viewer_is_forbidden(tb_case, viewer):
    from fastapi.testclient import TestClient

    import app as app_mod
    from app import app

    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][ACCIDENT_DRUM]
    tanner_token = identity.login(conn, "tanner", "bark-demo")["token"]
    viewer_token = identity.login(conn, "viewer", "bark-demo")["token"]

    old_conn = app_mod._conn
    app_mod._conn = None
    try:
        with TestClient(app) as client:
            r = client.post(
                f"/api/drums/{drum['id']}/close",
                headers={"X-Token": tanner_token},
                json={"channel": "转鼓页"},
            )
            assert r.status_code == 400, r.text
            assert MAIN_CHAIN in r.json()["error"]

            rv = client.post(
                f"/api/drums/{drum['id']}/close",
                headers={"X-Token": viewer_token},
                json={"channel": "转鼓页"},
            )
            assert rv.status_code == 401, rv.text
    finally:
        if app_mod._conn is not None and app_mod._conn is not old_conn:
            app_mod._conn.close()
        app_mod._conn = old_conn

    assert _stamp_count(conn, drum["id"]) == 0
