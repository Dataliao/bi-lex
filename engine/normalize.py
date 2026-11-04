"""归一化：把"人说的话"和"模型的输出"都收敛到可比较的形式。

三件事，都**不调模型**，因此可以完全单测：

1. **问题归一化**（`normalize_question`）：全角→半角、去空白与标点、小写、少量同义合并。
   用途两个：算 `query_trace.normalized_hash`（同一问题不同标点不该算两条痕迹）；
   给确定性路径做 key 匹配。
2. **相对时间归一化**（`extract_time_range`）：把"上月 / 近 7 天 / 上季度 / 年初至今"
   换算成**绝对闭开区间**，并以「时间基准」块注入 Prompt。
   为什么必须做：让模型自己用 `CURDATE()` 推「上月」，它会在月末、跨年这些边界上算错，
   而且错得**不报错**——只是数字偏了一点。这类错最难查（旧系统 D8 维度）。
3. **量词缩放提示**（`unit_hints`）：识别「万元 / 千元 / 亿 / 百分比」，
   把"需要乘 10000"这件事明确写进 Prompt，而不是指望模型自己想起来。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

from telemetry.logger import get_logger

log = get_logger(__name__)

# 只合并**确认等价**的说法。宁可少合并，也不要把"用户"和"客户"、"金额"和"数量"并到一起。
SYNONYMS: tuple[tuple[str, str], ...] = (
    ("订单量", "订单数"),
    ("订单数目", "订单数"),
    ("销售额", "销售金额"),
    ("营业额", "销售金额"),
)

_PUNCT = re.compile(r"[\s，。、；：！？,.;:!?\"'“”‘’（）()\[\]【】《》<>·\-—_~]+")


def to_halfwidth(text: str) -> str:
    """全角字符 → 半角（NFKC），并去掉零宽字符。

    CJK 汉字在 NFKC 下不变，变的是全角数字/字母/标点 —— 正好是会造成
    "看起来一样、字符串不等"的那部分。
    """
    normalized = unicodedata.normalize("NFKC", text or "")
    return normalized.replace("\u200b", "").replace("\ufeff", "")


def normalize_question(question: str) -> str:
    """问题归一化结果，只用于**比对**，不用于展示（展示必须是原句）。"""
    text = to_halfwidth(question).lower()
    text = _PUNCT.sub("", text)
    for src, dst in SYNONYMS:
        text = text.replace(src, dst)
    return text


def question_hash(question: str) -> str:
    return hashlib.sha256(normalize_question(question).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# 相对时间 → 绝对区间
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class TimeRange:
    """闭开区间 [start, end)。用闭开而不是闭闭，是为了让"本月"到"下月 1 号"自然衔接。"""

    label: str
    start: date
    end: date
    grain: str  # day | week | month | quarter | year

    def condition(self, column: str) -> str:
        return (
            f"{column} >= '{self.start.isoformat()}' AND {column} < '{self.end.isoformat()}'"
        )

    def readable(self) -> str:
        last = self.end - timedelta(days=1)
        return f"{self.start.isoformat()} 至 {last.isoformat()}（含首尾）"


def _add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, 1)


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _quarter_start(d: date) -> date:
    return date(d.year, (d.month - 1) // 3 * 3 + 1, 1)


_REL_DAY = re.compile(r"(今天|今日|昨天|昨日|前天)")
_REL_WEEK = re.compile(r"(本周|这周|上周)")
_REL_MONTH = re.compile(r"(本月|这个月|当月|上月|上个月)")
_REL_QUARTER = re.compile(r"(本季度|这季度|当季|上季度)")
_REL_YEAR = re.compile(r"(今年|本年|年初至今|ytd|去年|上一年)")
_REL_RECENT = re.compile(r"(?:最近|近|过去|前)\s*(\d+)\s*(天|日|周|个?月|年)")


def extract_time_range(question: str, today: date | None = None) -> TimeRange | None:
    """从问题里抽出相对时间。抽不到返回 None —— **不猜**。

    只认明确写法；"前段时间""最近"这种没有数字也不带单位的模糊说法一律不处理，
    宁可让模型问澄清，也不要把错误的区间注入 Prompt。
    """
    today = today or date.today()
    text = to_halfwidth(question).lower()

    m = _REL_RECENT.search(text)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        if n <= 0:
            return None
        if unit in ("天", "日"):
            start = today - timedelta(days=n - 1)
            return TimeRange(f"最近{n}天", start, today + timedelta(days=1), "day")
        if unit == "周":
            start = today - timedelta(weeks=n)
            return TimeRange(f"最近{n}周", start, today + timedelta(days=1), "week")
        if unit.endswith("月"):
            start = _add_months(_month_start(today), -n)
            return TimeRange(f"最近{n}个月", start, today + timedelta(days=1), "month")
        if unit == "年":
            start = date(today.year - n, 1, 1)
            return TimeRange(f"最近{n}年", start, today + timedelta(days=1), "year")

    m = _REL_DAY.search(text)
    if m:
        word = m.group(1)
        offset = {"今天": 0, "今日": 0, "昨天": 1, "昨日": 1, "前天": 2}[word]
        day = today - timedelta(days=offset)
        return TimeRange(word, day, day + timedelta(days=1), "day")

    m = _REL_WEEK.search(text)
    if m:
        word = m.group(1)
        monday = today - timedelta(days=today.weekday())
        if word in ("上周",):
            monday -= timedelta(days=7)
        return TimeRange(word, monday, monday + timedelta(days=7), "week")

    m = _REL_MONTH.search(text)
    if m:
        word = m.group(1)
        first = _month_start(today)
        if word in ("上月", "上个月"):
            first = _add_months(first, -1)
        return TimeRange(word, first, _add_months(first, 1), "month")

    m = _REL_QUARTER.search(text)
    if m:
        word = m.group(1)
        first = _quarter_start(today)
        if word == "上季度":
            first = _add_months(first, -3)
        return TimeRange(word, first, _add_months(first, 3), "quarter")

    m = _REL_YEAR.search(text)
    if m:
        word = m.group(1)
        if word == "去年" or word == "上一年":
            first = date(today.year - 1, 1, 1)
        else:
            first = date(today.year, 1, 1)
        return TimeRange(word, first, date(first.year + 1, 1, 1), "year")

    return None


# --------------------------------------------------------------------------
# 量词缩放
# --------------------------------------------------------------------------
UNIT_SCALES: tuple[tuple[str, int, str], ...] = (
    ("亿元", 100_000_000, "亿"),
    ("万元", 10_000, "万"),
    ("千元", 1_000, "千"),
)


def unit_hints(question: str) -> list[str]:
    text = to_halfwidth(question)
    hints: list[str] = []
    for word, scale, _ in UNIT_SCALES:
        if word in text:
            hints.append(f"「{word}」= {scale} 元，与金额列比较时数字需乘以 {scale}")
    return hints


def render_time_block(question: str, today: date | None = None, *, always: bool = False) -> str:
    """「时间基准」块。

    ⚠️ **默认只在问题真的含相对时间或量词时才输出**。
    给所有问题都加一句"今天是某天"，等于改动 32 道本来不需要它的题的 Prompt ——
    这正是 C1 那类"好心办坏事"的形态（当年整库铺注释净 −5）。
    `always=True` 只给调试用。
    """
    today = today or date.today()
    tr = extract_time_range(question, today)
    hints = unit_hints(question)
    if tr is None and not hints and not always:
        return ""

    lines = [f"今天是 {today.isoformat()}（周{'一二三四五六日'[today.weekday()]}）。"]
    if tr is not None:
        lines.append(
            f"问题中的「{tr.label}」= {tr.readable()}，"
            f"对应条件：时间列 >= '{tr.start.isoformat()}' AND 时间列 < '{tr.end.isoformat()}'。"
        )
    lines.extend(hints)
    return "【时间基准】\n" + "\n".join(lines)
