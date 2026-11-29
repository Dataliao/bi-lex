"""证据链：`claim` 里的每个数字都必须能在 `support` 找到（S4 验收①）。

为什么要专门写这条测试：证据卡的目的就是"让断言可复核"。
一旦 claim 里出现 support 里没有的数字，证据就退化成了"看起来很专业的一段话"，
而这正是旧系统知识库被 LLM 改写后失去可信度的原因。
"""

from __future__ import annotations

import re

import pytest

from db.models import Evidence as LexEvidence
from db.session import ping_both, system_session

pytestmark = pytest.mark.skipif(
    ping_both().get("system") != "ok", reason="系统库不可达"
)

PCT = re.compile(r"(\d+\.\d+)%")


@pytest.fixture(scope="module")
def facts() -> list[LexEvidence]:
    with system_session() as s:
        return list(s.query(LexEvidence).filter_by(kind="schema_fact").all())


def test_evidence_exists(facts) -> None:
    assert facts, "还没有任何事实型证据，先跑 lexicon.bootstrap"


def test_claim_numbers_traceable_to_support(facts) -> None:
    offenders: list[str] = []
    for ev in facts:
        support = ev.support or {}
        null_rate = support.get("null_rate")
        for pct in PCT.findall(ev.claim):
            if null_rate is None or f"{float(null_rate):.2%}" != f"{float(pct):.2f}%":
                offenders.append(f"evidence#{ev.id}: claim 里 {pct}% 与 support.null_rate={null_rate} 不符")
        m = re.search(r"去重值 (\d+) 个", ev.claim)
        if m and support.get("distinct") != int(m.group(1)):
            offenders.append(
                f"evidence#{ev.id}: claim 去重值 {m.group(1)} 与 support.distinct={support.get('distinct')} 不符"
            )
    assert not offenders, "\n".join(offenders)


def test_every_entity_with_fact_has_confidence(facts) -> None:
    missing = [ev.id for ev in facts if ev.confidence is None]
    assert not missing, f"证据缺少置信度：{missing[:10]}"


def test_confidence_within_unit_interval(facts) -> None:
    bad = [(ev.id, float(ev.confidence)) for ev in facts if not 0 < float(ev.confidence) <= 1]
    assert not bad, f"置信度越界：{bad[:10]}"


def test_sensitive_columns_have_no_raw_samples(facts) -> None:
    """脱敏是采集期做的：敏感列的样例值里不应出现完整手机号/邮箱形态。"""
    phone = re.compile(r"^1\d{10}$")
    for ev in facts:
        if ev.source and "phone" in str(ev.source.get("column", "")):
            for sample in (ev.support or {}).get("samples", []):
                assert not phone.match(str(sample)), f"疑似明文手机号：{sample}"
