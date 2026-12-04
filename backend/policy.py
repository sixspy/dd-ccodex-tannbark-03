"""业务不变量与校验。"""
from __future__ import annotations


class RuleError(Exception):
    """可预期业务拒绝。"""


class PermError(PermissionError):
  pass


def require_text(value: str, label: str, min_len: int = 1, max_len: int = 120) -> str:
    v = (value or "").strip()
    if len(v) < min_len:
        raise RuleError(f"{label}不能为空")
    if len(v) > max_len:
        raise RuleError(f"{label}过长")
    return v


def require_positive(n: float, label: str) -> float:
    try:
        x = float(n)
    except (TypeError, ValueError) as exc:
        raise RuleError(f"{label}须为数字") from exc
    if x <= 0:
        raise RuleError(f"{label}须大于零")
    return x


def require_non_negative(n: float, label: str) -> float:
    try:
        x = float(n)
    except (TypeError, ValueError) as exc:
        raise RuleError(f"{label}须为数字") from exc
    if x < 0:
        raise RuleError(f"{label}不能为负")
    return x


# 浸酸 pH 合理区间（演示口径）
PICKLE_PH_MIN = 1.8
PICKLE_PH_MAX = 3.2

# 厚度检选合格带（毫米）
GAUGE_THICK_MIN = 0.9
GAUGE_THICK_MAX = 1.6

# 未封存鞣液禁止正式结批
LIQUOR_MUST_SEAL_FOR_FORMAL = True

# 厚度不合格禁止裁样发运扣面积
GAUGE_MUST_PASS_FOR_CUT = True

# ---------------------------------------------------------------------------
# tannbark-03 · 转鼓超载联锁
# 主链路（工单写死）：转鼓超载报警未清除禁合闸运转
# 事故指纹：丙班超载报警未清却合闸运转转鼓
# ---------------------------------------------------------------------------

# 主链路口径字符串：所有拒绝信息、页面、交接文书都必须原样携带
DRUM_OVERLOAD_CHAIN = "转鼓超载报警未清除禁合闸运转"

# 争用段锁名（mutex_locks.kind 与页面/脚本统一使用，不得改名）
OVERLOAD_LOCK_NAME = "超载合闸锁"

# 负荷率（当前负荷/额定负荷）超过 100% 即判超载
DRUM_OVERLOAD_PCT_LIMIT = 100.0

# 甲路径落库边界标识：超载清除核验与正式合闸写入同事务
DRUM_CLOSE_BOUNDARY_JIA = "jia-same-tx"

# 乙路径（影子合闸匣）在本单被取舍段明确否决，不得实现、不得两路并用
DRUM_PATH_CHOSEN = "甲"


def drum_close_gate(*, alarm_active: bool, switch_state: str, channel: str = "转鼓页") -> None:
    """策略闸服务 · 合闸前纯策略判定（无 IO），由合闸联锁服务在同一事务内调用。

    - 存在「未清除」超载报警 → 拒绝（主链路）；
    - 转鼓已处合闸态 → 拒绝重复合闸（并发双成的状态层兜底）。
    """
    if alarm_active:
        raise RuleError(
            f"{DRUM_OVERLOAD_CHAIN}：超载报警尚未清除，"
            f"禁止合闸运转转鼓（来源栏：{channel or '转鼓页'}）"
        )
    if (switch_state or "").strip() == "合闸":
        raise RuleError("转鼓已处于合闸运转状态，禁止重复合闸")