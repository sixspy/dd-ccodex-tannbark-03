#!/usr/bin/env python3
"""race_tb_f03_load · tannbark-03 争用段并发双请求脚本。

锁名：「超载合闸锁」。
场景：夹具「超载未清却合闸运转」（fixtures/tb_f03_overload.json）中的
      争用试机转鼓 ZG-RACE-01（负荷正常、无未清报警），两个请求在同一
      屏障后并发 POST /api/drums/{id}/close。

判定（退出码）：
  0 = 恰好一成一拒，正式合闸栏仅一行，锁未双成；事故机位被甲闸拒绝且零新增；
  1 = 出现「超载合闸锁双成」/ 事故闸失效 / 正式栏多行。

用法：
  python race_tb_f03_load.py                 # 自启临时库 + uvicorn 栈
  python race_tb_f03_load.py --base-url http://127.0.0.1:13240
  python race_tb_f03_load.py --port 13247
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOCK_NAME = "超载合闸锁"
ACCIDENT_DRUM = "ZG-BING-03"
RACE_DRUM = "ZG-RACE-01"
MAIN_CHAIN = "转鼓超载报警未清除禁合闸运转"
ACCIDENT_FINGERPRINT = "丙班超载报警未清却合闸运转转鼓"
FIXTURE_NAME = "超载未清却合闸运转"


def _wait_health(base_url: str, timeout: float = 25.0) -> None:
    import httpx

    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        try:
            r = httpx.get(base_url + "/api/health", timeout=2.0)
            if r.status_code == 200:
                return
            last = f"status={r.status_code}"
        except Exception as exc:  # noqa: BLE001
            last = repr(exc)
        time.sleep(0.3)
    raise RuntimeError(f"服务未就绪：{last}")


def _start_self_hosted(port: int) -> tuple[str, str, threading.Thread]:
    """建临时库 → 建表 → 载入 f03 夹具 → 后台线程起 uvicorn。"""
    tmp = tempfile.NamedTemporaryFile(prefix="race_tb_f03_", suffix=".db", delete=False)
    tmp.close()
    db_path = tmp.name
    os.environ["TANNBARK_DB"] = db_path

    import uvicorn

    from app import app
    from backend import drum_load_flow
    from backend.store import bootstrap, connect

    c = connect(Path(db_path))
    bootstrap(c)
    case = drum_load_flow.load_fixture(c)
    c.close()
    if case.get("case_id") != "tannbark-03":
        raise RuntimeError("夹具装载异常")

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="race-tb-f03-uvicorn", daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    _wait_health(base_url)
    return base_url, db_path, thread


def _login(base_url: str) -> str:
    import httpx

    r = httpx.post(
        base_url + "/api/login",
        json={"username": "tanner", "password": "bark-demo"},
        timeout=10.0,
    )
    r.raise_for_status()
    token = r.json().get("token")
    if not token:
        raise RuntimeError("登录未返回 token")
    return token


def _find_drum(base_url: str, headers: dict[str, str], code: str) -> dict:
    import httpx

    r = httpx.get(base_url + "/api/drums", headers=headers, timeout=10.0)
    r.raise_for_status()
    for item in r.json().get("items", []):
        if item.get("drum_code") == code:
            return item
    raise RuntimeError(f"未找到转鼓 {code}")


def _stamps_for(base_url: str, headers: dict[str, str], drum_id: int) -> list[dict]:
    import httpx

    r = httpx.get(base_url + "/api/drum/close-stamps", headers=headers, timeout=10.0)
    r.raise_for_status()
    return [s for s in r.json().get("items", []) if s.get("drum_id") == drum_id]


def run(base_url: str | None, port: int) -> int:
    db_path = None
    server_thread = None
    if base_url:
        base = base_url.rstrip("/")
        _wait_health(base, timeout=10.0)
    else:
        base, db_path, server_thread = _start_self_hosted(port)

    import httpx

    print("=" * 78)
    print("tannbark-03 · race_tb_f03_load · 并发双请求")
    print(f"锁名：{LOCK_NAME}")
    print(f"事故指纹（现场）：{ACCIDENT_FINGERPRINT}")
    print(f"夹具（复现）：    {FIXTURE_NAME}")
    print(f"主链路：{MAIN_CHAIN}")
    print(f"目标服务：{base}" + (f" · 临时库 {db_path}" if db_path else ""))
    print("=" * 78)

    token = _login(base)
    headers = {"X-Token": token}

    accident = _find_drum(base, headers, ACCIDENT_DRUM)
    race = _find_drum(base, headers, RACE_DRUM)
    print(
        f"\n[灯栏/戳栏] 事故机 {ACCIDENT_DRUM}（{accident.get('shift')}）："
        f"lamp={accident.get('lamp')}({accident.get('lamp_text')}) "
        f"alarm_active={accident.get('alarm_active')} can_close={accident.get('can_close')} "
        f"latest_stamp={accident.get('latest_stamp_code')}"
    )
    print(
        f"[灯栏/戳栏] 争用机 {RACE_DRUM}：lamp={race.get('lamp')} "
        f"can_close={race.get('can_close')} id={race['id']}"
    )

    # ---- 1) 事故复现：报警未清却合闸 → 必须被甲闸拒绝，正式栏零新增 ----
    print("\n-- 段一：夹具「超载未清却合闸运转」复现（单请求，事故机）--")
    ra = httpx.post(
        f"{base}/api/drums/{accident['id']}/close",
        headers=headers,
        json={"channel": "race_tb_f03_load-事故复现"},
        timeout=15.0,
    )
    try:
        body_a = ra.json()
    except Exception:  # noqa: BLE001
        body_a = {"raw": ra.text}
    print(f"POST {ACCIDENT_DRUM}/close -> HTTP {ra.status_code} | {body_a.get('error', body_a)}")
    accident_stamps = _stamps_for(base, headers, accident["id"])
    accident_blocked = ra.status_code == 400 and MAIN_CHAIN in str(body_a.get("error", ""))
    accident_zero = len(accident_stamps) == 0
    print(
        f"甲侧抄录「报警未清仍增正式合闸行」："
        f"{'红！正式栏出现 ' + str(len(accident_stamps)) + ' 行' if not accident_zero else '绿：拒绝且正式合闸栏零新增'}"
    )

    # ---- 2) 乙侧真值闸：投影不得假绿 ----
    detail = httpx.get(f"{base}/api/drums/{accident['id']}", headers=headers, timeout=10.0)
    detail_json = detail.json().get("item", detail.json())
    honest_red = (
        detail.status_code == 200
        and detail_json.get("lamp") == "red"
        and detail_json.get("can_close") is False
    )
    print(
        "乙侧抄录「转鼓页把报警刷成可合闸假绿」："
        f"{'红！投影为可合闸假绿' if not honest_red else '绿：服务端投影红灯且 can_close=false，页面只许绑定该真值'}"
    )

    # ---- 3) 争用段：屏障后并发双请求 ----
    print("\n-- 段二：争用段并发双请求（锁「超载合闸锁」，目标 " + RACE_DRUM + "）--")
    barrier = threading.Barrier(2)
    results: list[tuple[int, int, dict]] = []
    result_lock = threading.Lock()

    def one_request(idx: int) -> None:
        barrier.wait(timeout=20.0)
        try:
            r = httpx.post(
                f"{base}/api/drums/{race['id']}/close",
                headers=headers,
                json={
                    "channel": f"race_tb_f03_load-dual-{idx}",
                    "request_token": f"race-http-{idx}",
                },
                timeout=20.0,
            )
            try:
                payload = r.json()
            except Exception:  # noqa: BLE001
                payload = {"raw": r.text}
            with result_lock:
                results.append((idx, r.status_code, payload))
        except Exception as exc:  # noqa: BLE001
            with result_lock:
                results.append((idx, 0, {"error": f"{type(exc).__name__}: {exc}"}))

    threads = [threading.Thread(target=one_request, args=(i,), name=f"race-req-{i}") for i in range(2)]
    t0 = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=40.0)
    elapsed = time.time() - t0

    results.sort(key=lambda x: x[0])
    for idx, status, payload in results:
        tag = "成功" if status == 200 else "被拒"
        stamp = (payload.get("stamp") or {}).get("stamp_code") if isinstance(payload, dict) else None
        print(f"  请求{idx} -> HTTP {status}（{tag}） stamp={stamp} err={payload.get('error','') if isinstance(payload, dict) else ''}")
    print(f"  并发耗时 {elapsed:.2f}s")

    race_stamps = _stamps_for(base, headers, race["id"])
    ok_count = sum(1 for _, status, _ in results if status == 200)
    double_success = ok_count >= 2 or len(race_stamps) > 1
    print(
        f"争用抄录「超载合闸锁双成」：成功 {ok_count}/2，"
        f"正式合闸栏 {RACE_DRUM} 行数={len(race_stamps)}"
    )
    if double_success:
        print("  判定：红 —— 超载合闸锁双成！")
    else:
        print("  判定：绿 —— 恰好一成一拒，锁未双成，正式栏仅一行。")

    # ---- 交接第二联 · 分屏抄录 ----
    print("\n" + "=" * 78)
    print("交接第二联 · 分屏抄录")
    print(f"  甲侧｜报警未清仍增正式合闸行：{'未发生（零新增，甲同事务闸生效）' if accident_blocked and accident_zero else '发生！'}")
    print(f"  乙侧｜转鼓页把报警刷成可合闸假绿：{'未发生（红灯真值，页面禁假绿）' if honest_red else '发生！'}")
    print(f"  争用｜超载合闸锁双成：{'发生！' if double_success else '未发生（一成一拒，正式栏一行）'}")
    print("=" * 78)

    ok = accident_blocked and accident_zero and honest_red and not double_success and ok_count == 1 and len(race_stamps) == 1
    if server_thread is not None:
        # 守护线程随进程退出；若 uvicorn server 句柄可拿到则优雅退出
        try:
            import uvicorn  # noqa: F401
        except Exception:  # noqa: BLE001
            pass
    return 0 if ok else 1


def main() -> None:
    ap = argparse.ArgumentParser(description="tannbark-03 超载合闸锁并发双请求")
    ap.add_argument("--base-url", default="", help="已运行的服务地址；缺省自启临时栈")
    ap.add_argument("--port", type=int, default=int(os.environ.get("RACE_TB_F03_PORT", "13247")))
    args = ap.parse_args()
    sys.exit(run(args.base_url or None, args.port))


if __name__ == "__main__":
    main()
