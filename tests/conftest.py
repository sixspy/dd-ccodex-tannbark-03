"""tb_f03 共用夹具：每测一个临时库，载入「超载未清却合闸运转」事故夹具。

本文件只提供库与夹具装载入口；被测服务在红灯阶段尚不存在时，
各测试模块顶部的导入会先以收集错误见红。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.store import bootstrap, connect  # noqa: E402


@pytest.fixture()
def tb_case(tmp_path, monkeypatch):
    """返回 {db_path, conn, case}；case 为夹具装载结果（含解析后的 drum/id）。"""
    from backend import drum_load_flow

    db_path = tmp_path / "tb_f03_case.db"
    conn = connect(db_path)
    bootstrap(conn)
    case = drum_load_flow.load_fixture(conn)
    monkeypatch.setenv("TANNBARK_DB", str(db_path))
    try:
        yield {"db_path": db_path, "conn": conn, "case": case}
    finally:
        conn.close()


@pytest.fixture()
def tanner():
    """与 fixtures/seed.json 中 tanner（工段长，写权限）一致的用户字典。"""
    return {"id": 1, "username": "tanner", "display_name": "鞣制工", "role": "工段长"}


@pytest.fixture()
def viewer():
    return {"id": 2, "username": "viewer", "display_name": "参观员", "role": "只读"}
