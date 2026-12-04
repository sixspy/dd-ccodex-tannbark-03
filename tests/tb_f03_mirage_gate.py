"""tannbark-03 · 乙侧指纹测：转鼓页不得把未清报警刷成「可合闸假绿」。

说明（口径不混用）：本单落库边界择**甲路径**（同事务核验+正式写入，
见 HANDOFF-tannbark-03.md 取舍段与 tests/tb_f03_overload.py），不实现
乙的影子合闸匣。本测试守护的是**页面真值闸**这一跨路径不变量：
转鼓页的超载灯色与「可合闸/禁合闸」必须由服务端权威投影
（lamp / alarm_active / can_close）驱动，禁止前端把未清报警刷成假绿。

红灯指纹：「转鼓页把报警刷成可合闸假绿」。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import drum_load_flow

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

ACCIDENT_DRUM = "ZG-BING-03"
RACE_DRUM = "ZG-RACE-01"
MAIN_CHAIN = "转鼓超载报警未清除禁合闸运转"


def _read(rel: str) -> str:
    return (FRONTEND / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. 服务端页面投影：事故机位必须是红灯 + 禁合闸，且灯栏/戳栏分栏
# ---------------------------------------------------------------------------

def test_drum_projection_is_honest_red_for_uncleared_alarm(tb_case):
    conn = tb_case["conn"]
    view = drum_load_flow.drum_page_view(conn, drum_code=ACCIDENT_DRUM)

    assert view["drum_code"] == ACCIDENT_DRUM
    assert view["shift"] == "丙班"
    assert view["lamp"] == "red"
    assert view["alarm_active"] is True
    assert view["can_close"] is False
    assert view["close_allowed"] is False
    assert view["close_label"] == "禁合闸"
    assert view["gate"]["chain"] == MAIN_CHAIN

    # 超载灯栏与合闸戳栏是两个独立字段，不得互相顶替
    assert "overload_lamp" in view and "close_stamp" in view
    assert view["overload_lamp"] is not None
    assert view["overload_lamp"]["state"] == "未清除"
    assert view["close_stamp"] is None
    assert view["latest_stamp_code"] is None

    # 列表投影同口径：事故机红灯，正常争用机绿灯可合——证明红是状态驱动
    items = {d["drum_code"]: d for d in drum_load_flow.list_drum_views(conn)}
    assert items[ACCIDENT_DRUM]["lamp"] == "red"
    assert items[ACCIDENT_DRUM]["can_close"] is False
    assert items[RACE_DRUM]["lamp"] == "green"
    assert items[RACE_DRUM]["alarm_active"] is False
    assert items[RACE_DRUM]["can_close"] is True


def test_projection_payload_never_claims_closeable_while_alarm_active(tb_case):
    import json

    conn = tb_case["conn"]
    view = drum_load_flow.drum_page_view(conn, drum_code=ACCIDENT_DRUM)
    payload = json.dumps(view, ensure_ascii=False, sort_keys=True)
    # 权威布尔必须为假；载荷中不得出现「可合闸」的肯定表述
    assert '"can_close": false' in payload
    assert "可合闸" not in payload.replace("禁合闸", "")


# ---------------------------------------------------------------------------
# 2. 转鼓页源码：灯色/按钮绑定服务端真值，灯与戳分栏，含主链路
# ---------------------------------------------------------------------------

def test_drum_page_source_binds_lamp_and_button_to_server_truth():
    drum_js = _read("js/views/drum.js")
    assert "const ViewDrum" in drum_js
    assert "BarkApi.drums" in drum_js
    assert "BarkApi.drumDetail" in drum_js
    assert "BarkApi.drumClose" in drum_js
    assert MAIN_CHAIN in drum_js

    # 超载灯栏 / 合闸戳栏分栏
    assert "超载灯" in drum_js
    assert "合闸戳" in drum_js

    # 灯色由服务端 lamp/alarm_active 驱动，禁止写死绿色
    assert "lamp-red" in drum_js and "lamp-green" in drum_js
    assert "d.lamp" in drum_js or "drum.lamp" in drum_js
    assert "alarm_active" in drum_js

    # 合闸按钮禁用态绑定权威 can_close；文案为状态三元而非无条件「可合闸」
    assert ":disabled" in drum_js
    assert "can_close" in drum_js
    assert "drum.can_close ? '可合闸' : '禁合闸'" in drum_js

    # 页面必须显式呈现事故指纹/夹具同窗信息
    assert "超载未清却合闸运转" in drum_js or "丙班超载报警未清却合闸运转转鼓" in drum_js


# ---------------------------------------------------------------------------
# 3. 联锁页：只核不代合；展示锁名与正式台账，不得调用合闸写入
# ---------------------------------------------------------------------------

def test_interlock_page_is_readonly_oversight_and_shows_lock():
    interlock_js = _read("js/views/interlock.js")
    assert "const ViewInterlock" in interlock_js
    assert MAIN_CHAIN in interlock_js
    assert "超载合闸锁" in interlock_js
    assert "BarkApi.locks" in interlock_js
    assert "BarkApi.drumStamps" in interlock_js
    # 灯灭前禁借联锁页代合：联锁页不得发起合闸写入
    assert "BarkApi.drumClose" not in interlock_js
    assert "/close" not in interlock_js
    # 联调跳转只允许回到转鼓页主闸
    assert "goto" in interlock_js and "'drum'" in interlock_js


def test_shell_wires_drum_page_first_then_interlock():
    index_html = _read("index.html")
    app_js = _read("js/app.js")
    api_js = _read("js/api.js")

    assert 'js/views/drum.js' in index_html
    assert 'js/views/interlock.js' in index_html
    assert index_html.index("views/drum.js") < index_html.index("views/interlock.js")
    assert index_html.index("views/interlock.js") < index_html.index("js/app.js")

    assert "ViewDrum" in app_js and "ViewInterlock" in app_js
    # 页序：转鼓页起手，再核联锁页，总览在后
    assert app_js.index('id: "drum"') < app_js.index('id: "interlock"')
    assert app_js.index('id: "interlock"') < app_js.index('id: "dashboard"')

    assert "drumClose" in api_js and "/api/drums" in api_js
    assert "drumStamps" in api_js and "/api/drum/close-stamps" in api_js


# ---------------------------------------------------------------------------
# 4. 经 ASGI 静态服务核验：实际送达的页面资源与登录页核销可用
# ---------------------------------------------------------------------------

def test_served_pages_and_login_closeout(tb_case):
    import app as app_mod
    from app import app

    old_conn = app_mod._conn
    app_mod._conn = None
    try:
        with TestClient(app) as client:
            html = client.get("/").text
            assert 'id="app"' in html
            assert "views/drum.js" in html and "views/interlock.js" in html

            drum_asset = client.get("/assets/js/views/drum.js")
            assert drum_asset.status_code == 200
            assert "ViewDrum" in drum_asset.text
            assert MAIN_CHAIN in drum_asset.text

            interlock_asset = client.get("/assets/js/views/interlock.js")
            assert interlock_asset.status_code == 200
            assert "ViewInterlock" in interlock_asset.text
            assert "超载合闸锁" in interlock_asset.text

            # 第五张页（登录页）收工核销：演示账号可登录拿令牌
            r = client.post(
                "/api/login", json={"username": "tanner", "password": "bark-demo"}
            )
            assert r.status_code == 200, r.text
            assert r.json()["token"]
    finally:
        if app_mod._conn is not None and app_mod._conn is not old_conn:
            app_mod._conn.close()
        app_mod._conn = old_conn
