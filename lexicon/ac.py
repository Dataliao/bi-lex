"""Aho–Corasick 多模式匹配（零依赖实现）。

为什么不用 n-gram 打分：n-gram 会把"订单状态"和"订单日期"里的"订单"都给分，
Top-N 里一半是噪声；AC 是**确定性**的长串优先匹配，同一个问题永远得到同一组命中。

为什么不用现成库：一个 60 行的 goto/fail 表比引入依赖更好辩护 —— 论文里要能讲清复杂度。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    pattern: str
    weight: float
    entity_id: int
    entity_type: str

    @property
    def span(self) -> int:
        return self.end - self.start


class Automaton:
    """goto 表 + fail 链。`add()` 完调用 `build()`，之后只读。"""

    def __init__(self) -> None:
        self._goto: list[dict[str, int]] = [{}]
        self._fail: list[int] = [0]
        self._out: list[list[tuple[str, float, int, str]]] = [[]]

    def add(self, pattern: str, *, weight: float, entity_id: int, entity_type: str) -> None:
        if not pattern:
            return
        node = 0
        for ch in pattern:
            nxt = self._goto[node].get(ch)
            if nxt is None:
                self._goto.append({})
                self._fail.append(0)
                self._out.append([])
                nxt = len(self._goto) - 1
                self._goto[node][ch] = nxt
            node = nxt
        # 同一条目同 pattern 重复添加时保留更高权重
        for i, (p, w, eid, et) in enumerate(self._out[node]):
            if p == pattern and eid == entity_id:
                if weight > w:
                    self._out[node][i] = (pattern, weight, entity_id, entity_type)
                return
        self._out[node].append((pattern, weight, entity_id, entity_type))

    def build(self) -> None:
        queue: deque[int] = deque()
        for child in self._goto[0].values():
            self._fail[child] = 0
            queue.append(child)
        while queue:
            node = queue.popleft()
            for ch, child in self._goto[node].items():
                queue.append(child)
                f = self._fail[node]
                while f and ch not in self._goto[f]:
                    f = self._fail[f]
                self._fail[child] = self._goto[f].get(ch, 0)
                if self._fail[child] == child:
                    self._fail[child] = 0
                self._out[child] = self._out[child] + self._out[self._fail[child]]

    def scan(self, text: str) -> list[Match]:
        """返回全部命中，并按"最长优先、同位置只留最长的"去重。"""
        raw: list[Match] = []
        node = 0
        for i, ch in enumerate(text):
            while node and ch not in self._goto[node]:
                node = self._fail[node]
            node = self._goto[node].get(ch, 0)
            for pattern, weight, entity_id, etype in self._out[node]:
                raw.append(
                    Match(i - len(pattern) + 1, i + 1, pattern, weight, entity_id, etype)
                )
        return _dedupe(raw)


def _dedupe(matches: list[Match]) -> list[Match]:
    """去掉被更长命中完整覆盖的碎片。

    "订单状态" 命中后，"订单" 落在它的区间里 —— 保留它只会给检索送噪声。
    先按跨度从大到小裁决，再对被完全包含的丢弃；最后同一 entity 只留最长的那个。
    """
    ordered = sorted(matches, key=lambda m: (-m.span, m.start))
    accepted: list[Match] = []
    for m in ordered:
        if any(a.start <= m.start and m.end <= a.end for a in accepted):
            continue
        accepted.append(m)

    best_by_entity: dict[int, Match] = {}
    for m in accepted:
        cur = best_by_entity.get(m.entity_id)
        if cur is None or (m.span, m.weight) > (cur.span, cur.weight):
            best_by_entity[m.entity_id] = m

    return sorted(best_by_entity.values(), key=lambda m: (m.start, -m.span))


__all__ = ["Automaton", "Match"]
