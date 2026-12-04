"""tannbark-03 · 争用段测：锁名「超载合闸锁」，并发双请求不得双成。

红灯指纹：「超载合闸锁双成」——若同名锁允许两个并发合闸同时成功，
本测断言失败（红）。救绿口径：
  1. 锁争用服务以 mutex_locks(kind='超载合闸锁', ref_id=drum_id) 的
     UNIQUE 约束 + 逐次唯一 holder 令牌做原子抢占，败者立即 RuleError；
  2. 合闸临界事务内复读转鼓状态，已合闸则拒绝重复合闸；
  3. 无论败在锁层还是状态层，正式合闸栏恰好一行。

配套并发双请求脚本：race_tb_f03_load.py（真实 HTTP 双请求）。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend import drum_close_flow, drum_lock_flow, policy
from backend.store import connect

LOCK_NAME = "超载合闸锁"
RACE_DRUM = "ZG-RACE-01"


def test_lock_name_constant_is_exactly_overload_close_lock():
    assert drum_lock_flow.LOCK_NAME == LOCK_NAME
    assert policy.OVERLOAD_LOCK_NAME == LOCK_NAME


def test_named_lock_atomically_rejects_second_holder(tb_case):
    conn = tb_case["conn"]
    drum = tb_case["case"]["drums"][RACE_DRUM]

    token_a = drum_lock_flow.acquire_close_lock(conn, drum["id"], holder_token="token-A")
    assert token_a == "token-A"

    conn2 = connect(tb_case["db_path"])
    try:
        with pytest.raises(policy.RuleError) as exc:
            drum_lock_flow.acquire_close_lock(conn2, drum["id"], holder_token="token-B")
        assert LOCK_NAME in str(exc.value)
    finally:
        conn2.close()

    row = conn.execute(
        "SELECT holder FROM mutex_locks WHERE kind=? AND ref_id=?",
        (LOCK_NAME, drum["id"]),
    ).fetchone()
    assert row is not None and row["holder"] == "token-A"

    drum_lock_flow.release_close_lock(conn, drum["id"], "token-A")
    gone = conn.execute(
        "SELECT COUNT(*) FROM mutex_locks WHERE kind=? AND ref_id=?",
        (LOCK_NAME, drum["id"]),
    ).fetchone()[0]
    assert gone == 0


def test_concurrent_dual_close_exactly_one_success_and_one_stamp(tb_case, tanner):
    db_path = tb_case["db_path"]
    drum = tb_case["case"]["drums"][RACE_DRUM]

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, int, str]] = []
    outcome_lock = threading.Lock()

    def worker(idx: int) -> None:
        c = connect(db_path)
        try:
            barrier.wait(timeout=15)
            try:
                res = drum_close_flow.close_drum(
                    c,
                    tanner,
                    drum_code=RACE_DRUM,
                    channel="并发双请求",
                    request_token=f"race-token-{idx}",
                )
                with outcome_lock:
                    outcomes.append(("ok", idx, res["stamp"]["stamp_code"]))
            except Exception as exc:  # noqa: BLE001 - 争用败者必须是被拒而非崩溃
                with outcome_lock:
                    outcomes.append(("fail", idx, f"{type(exc).__name__}: {exc}"))
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(worker, [0, 1]))

    oks = [o for o in outcomes if o[0] == "ok"]
    fails = [o for o in outcomes if o[0] == "fail"]

    # 核心断言：双成即红（失败信息直接抄录争用指纹）
    assert len(oks) == 1, (
        f"超载合闸锁双成：{len(oks)} 个并发合闸同时成功；outcomes={outcomes}"
    )
    assert len(fails) == 1, f"应恰好一成一拒，实际 outcomes={outcomes}"
    assert "超载合闸锁" in fails[0][2] or "重复合闸" in fails[0][2] or "已合闸" in fails[0][2]

    checker = connect(db_path)
    try:
        stamp_n = checker.execute(
            "SELECT COUNT(*) FROM drum_close_stamps WHERE drum_id=?", (drum["id"],)
        ).fetchone()[0]
        assert stamp_n == 1, f"正式合闸栏应为 1 行，实际 {stamp_n}"

        unit = checker.execute(
            "SELECT switch_state, run_state FROM drum_units WHERE id=?", (drum["id"],)
        ).fetchone()
        assert unit["switch_state"] == "合闸"
        assert unit["run_state"] == "运转"

        lock_n = checker.execute(
            "SELECT COUNT(*) FROM mutex_locks WHERE kind=?", (LOCK_NAME,)
        ).fetchone()[0]
        assert lock_n == 0, "临界区结束后锁应释放"

        stamp = checker.execute(
            "SELECT stamp_code, holder_token, boundary FROM drum_close_stamps WHERE drum_id=?",
            (drum["id"],),
        ).fetchone()
        assert stamp["boundary"] == "jia-same-tx"
        assert stamp["holder_token"] in {"race-token-0", "race-token-1"}
    finally:
        checker.close()


def test_race_script_artifact_present():
    root = Path(__file__).resolve().parents[1]
    script = root / "race_tb_f03_load.py"
    assert script.is_file(), "缺少并发双请求脚本 race_tb_f03_load.py"
    text = script.read_text(encoding="utf-8")
    assert LOCK_NAME in text
    assert "ThreadPool" in text or "Thread" in text
    assert "/api/drums" in text and "/close" in text
