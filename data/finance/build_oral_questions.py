#!/usr/bin/env python
"""实测 20 道口语化 / 同义词测试题的金标准 SQL，并输出文档素材 Markdown。

用法：
    MYSQL_DATABASE=finance_v2 python data/finance/build_oral_questions.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engine.execute import execute  # noqa: E402

# id, 小标题, 口语化问题, 考察点, 维度标签, SQL
QUESTIONS: list[tuple[str, str, str, str, str, str]] = [
    ("T01", "已入账的单子有几张",
     "咱账上现在有多少张单子是已经入完账的？",
     "「单子」→凭证；「入完账」→已记账",
     "计数 / 单表 / 条件表达式",
     "SELECT COUNT(*) AS 已入账凭证数 FROM vouchers WHERE status = '已记账'"),

    ("T02", "谁经手的单子最多",
     "做单的人里，谁经手的单子最多？把人和张数都列出来。",
     "「做单的人」→制单人；「经手」→制单",
     "聚合统计 / 两表 / 多维分组+排序",
     "SELECT e.emp_name AS 做单人, COUNT(*) AS 张数 FROM vouchers v JOIN employees e ON e.employee_id = v.maker_id GROUP BY e.emp_name, e.emp_no ORDER BY 张数 DESC, e.emp_no"),

    ("T03", "去年每月流水",
     "去年一整年，每个月账上的流水大概是多少？",
     "「流水」→凭证金额合计；「账上」→会计期间",
     "时间序列 / 两表 / 按月",
     "SELECT p.period_code AS 期间, SUM(v.total_amount) AS 流水金额 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id WHERE p.fiscal_year = 2025 GROUP BY p.period_code ORDER BY p.period_code"),

    ("T04", "本月挂账最多的科目",
     "2026年10月，哪个科目账上挂的钱最多？给前5名。",
     "「挂的钱」→期末借方余额",
     "TopN / 两表 / 按月 / 分组+排序+LIMIT",
     "SELECT a.account_name AS 科目, b.closing_debit AS 期末挂账 FROM ledger_balances b JOIN accounts a ON a.account_id = b.account_id WHERE b.period_id = 34 AND b.closing_debit > 0 ORDER BY b.closing_debit DESC, a.account_code LIMIT 5"),

    ("T05", "银行存款底下有几个账户",
     "「银行存款」这个大科目底下，具体分了哪几个账户？",
     "「大科目」→一级科目；「账户」→末级科目；自关联",
     "明细查询 / 三表 / 自关联",
     "SELECT c.account_name AS 具体账户, b.closing_debit AS 期末借方余额 FROM accounts p JOIN accounts c ON c.parent_id = p.account_id AND c.is_leaf = 1 JOIN ledger_balances b ON b.account_id = c.account_id WHERE p.account_name = '银行存款' AND b.period_id = 34 ORDER BY b.closing_debit DESC"),

    ("T06", "三种单子各占多少",
     "已入账的单子里，收款、付款、转账三种单子各占多大比例？",
     "「单子」→凭证；占比计算；标量子子查询作分母",
     "占比计算 / 两表 / 条件聚合",
     "SELECT t.type_name AS 凭证类型, ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM vouchers WHERE status = '已记账'), 2) AS 占比 FROM vouchers v JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id WHERE v.status = '已记账' GROUP BY t.type_name ORDER BY 占比 DESC"),

    ("T07", "各状态单子的张数和金额",
     "各种状态的单子，各有几张、总共值多少钱？",
     "「状态」→凭证状态；「值多少钱」→金额合计；多聚合",
     "聚合统计 / 单表 / 多聚合",
     "SELECT status AS 凭证状态, COUNT(*) AS 凭证数, SUM(total_amount) AS 金额合计 FROM vouchers GROUP BY status ORDER BY 凭证数 DESC"),

    ("T08", "借贷方向的末级科目数",
     "末级科目里，借方科目和贷方科目各有多少个？按科目大类分开算。",
     "「科目大类」→科目类别；「借方/贷方」→余额方向；条件聚合",
     "聚合统计 / 单表 / 条件聚合",
     "SELECT category AS 科目类别, SUM(CASE WHEN balance_direction = '借' THEN 1 ELSE 0 END) AS 借方科目数, SUM(CASE WHEN balance_direction = '贷' THEN 1 ELSE 0 END) AS 贷方科目数 FROM accounts WHERE is_leaf = 1 GROUP BY category ORDER BY category"),

    ("T09", "下级科目最多的大科目",
     "哪些大科目底下挂的末级科目最多？只看真有下级的。",
     "「大科目」→一级科目；「挂的」→下级；自关联 + HAVING",
     "计数 / 自关联 / HAVING",
     "SELECT p.account_name AS 一级科目, COUNT(c.account_id) AS 末级科目数 FROM accounts p LEFT JOIN accounts c ON c.parent_id = p.account_id AND c.is_leaf = 1 WHERE p.level = 1 GROUP BY p.account_name, p.account_code HAVING COUNT(c.account_id) > 0 ORDER BY 末级科目数 DESC, p.account_code"),

    ("T10", "三种单子平均几行明细",
     "收款、付款、转账这三种单子，平均每张有几行明细？",
     "「明细」→凭证明细分录；相关子查询 + AVG",
     "聚合统计 / 两表 / 相关子查询",
     "SELECT t.type_name AS 凭证类型, ROUND(AVG((SELECT COUNT(*) FROM voucher_entries e WHERE e.voucher_id = v.voucher_id)), 2) AS 平均分录数 FROM vouchers v JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id GROUP BY t.type_name ORDER BY 平均分录数 DESC"),

    ("T11", "复核了但没入账的单子",
     "有复核记录、但还没入账的单子有多少张？",
     "「复核」→审核；「入账」→记账；EXISTS / NOT EXISTS",
     "计数 / 单表 / EXISTS",
     "SELECT COUNT(*) AS 只复核未入账凭证数 FROM vouchers v WHERE v.status = '已审核' AND EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id AND l.action = '审核') AND NOT EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id AND l.action = '记账')"),

    ("T12", "年底管理费各细项花了多少",
     "2025年12月，管理费下面各个细项分别花了多少钱？",
     "「管理费」→管理费用；「细项」→二级科目；「花了多少钱」→借方发生额",
     "聚合统计 / 四表 / 按月",
     "SELECT c.account_name AS 费用细项, SUM(b.period_debit) AS 花费金额 FROM accounts p JOIN accounts c ON c.parent_id = p.account_id JOIN ledger_balances b ON b.account_id = c.account_id JOIN accounting_periods per ON per.period_id = b.period_id WHERE p.account_name = '管理费用' AND per.fiscal_year = 2025 AND per.month = 12 GROUP BY c.account_name ORDER BY 花费金额 DESC"),

    ("T13", "累计折旧每月末剩多少",
     "「累计折旧」这个科目，每个月末还剩多少贷方余额？",
     "「还剩」→期末；时间序列",
     "时间序列 / 三表 / 按月",
     "SELECT p.period_code AS 期间, b.closing_credit AS 期末贷方余额 FROM ledger_balances b JOIN accounts a ON a.account_id = b.account_id JOIN accounting_periods p ON p.period_id = b.period_id WHERE a.account_name = '累计折旧' ORDER BY p.period_code"),

    ("T14", "资产科目里有没有贷方余额的",
     "资产类的科目里，有没有余额方向是贷方的？本月末它们挂了多少？",
     "「余额方向是贷方」→备抵科目；「本月末」→2026-10",
     "明细查询 / 两表 / 条件表达式",
     "SELECT a.account_name AS 科目, b.closing_credit AS 期末贷方余额 FROM accounts a JOIN ledger_balances b ON b.account_id = a.account_id WHERE a.category = '资产' AND a.balance_direction = '贷' AND b.period_id = 34"),

    ("T15", "今年金额最大的单子",
     "今年（2026）哪几张单子的金额最大？列前5张。",
     "「单子」→凭证；TopN + 按年过滤",
     "TopN / 三表 / 按年 / 分组+排序+LIMIT",
     "SELECT v.voucher_no AS 单号, v.total_amount AS 金额, t.type_name AS 单子类型 FROM vouchers v JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id JOIN accounting_periods p ON p.period_id = v.period_id WHERE p.fiscal_year = 2026 ORDER BY v.total_amount DESC, v.voucher_no LIMIT 5"),

    ("T16", "到底有多少人经手过单子",
     "算下来到底有多少个不同的同事经手过单子？",
     "「同事」→员工；「经手」→制单；COUNT DISTINCT",
     "计数 / 单表 / COUNT_DISTINCT",
     "SELECT COUNT(DISTINCT maker_id) AS 经手人数 FROM vouchers"),

    ("T17", "超过平均金额的单子",
     "金额超过所有单子平均水平的，有多少张？",
     "「平均水平」→AVG；标量子子查询",
     "计数 / 单表 / 标量子查询",
     "SELECT COUNT(*) AS 超均值凭证数 FROM vouchers WHERE total_amount > (SELECT AVG(total_amount) FROM vouchers)"),

    ("T18", "今年每月各类单子的张数",
     "今年每个月，收款、付款、转账单子分别开了多少张？",
     "「开了多少张」→凭证数；多维分组",
     "聚合统计 / 三表 / 多维分组+排序 / 按月",
     "SELECT p.period_code AS 期间, t.type_name AS 单子类型, COUNT(*) AS 张数 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id WHERE p.fiscal_year = 2026 GROUP BY p.period_code, t.type_name ORDER BY p.period_code, 张数 DESC"),

    ("T19", "金额最大的那张传票",
     "金额最大的那张传票是哪张？单号、金额、状态都给我。",
     "「传票」→凭证；「单号」→凭证号",
     "TopN / 单表 / 分组+排序+LIMIT",
     "SELECT voucher_no AS 单号, total_amount AS 金额, status AS 状态 FROM vouchers ORDER BY total_amount DESC, voucher_no LIMIT 1"),

    ("T20", "每季度开了多少单子",
     "按季度算，咱们每个季度大概开了多少张单子？",
     "「单子」→凭证；「季度」→会计期间.quarter",
     "时间序列 / 两表 / 按季度",
     "SELECT p.quarter AS 季度, COUNT(*) AS 单子数 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id GROUP BY p.quarter ORDER BY p.quarter"),
]


def main() -> None:
    checked = []
    failed = []
    for qid, title, oral, hint, dims, sql in QUESTIONS:
        result = execute(sql)
        if not result.ok or not result.rows:
            failed.append(f"{qid}: {result.error_message or '结果为空'}")
            continue
        checked.append((qid, title, oral, hint, dims, sql, len(result.rows)))
        print(f"{qid}  {len(result.rows):>3} 行  {oral[:30]}")

    if failed:
        for line in failed:
            print("FAIL:", line)
        raise SystemExit(1)

    lines = [
        "# 财务域 NL2SQL 测试题（口语化 / 同义词版）",
        "",
        "## 使用说明",
        "",
        "本套题共 20 道，基于 `finance_v2` 财务总账库（10 表 / 28,470 行）。"
        "题目刻意使用日常口语和财务同义词，例如「单子 / 传票」指凭证、「明细」指凭证明细分录、"
        "「账户」指末级科目、「复核」指审核、「入完账」指已记账，用来检验系统对非标准说法的理解能力。",
        "",
        "每题标注考察点与维度标签，参考答案金标准 SQL 均已在 `finance_v2` 实测通过，"
        "结果非空，行数为实测值。",
        "",
        "口径提醒：科目余额表只统计状态为「已记账」的凭证；数据集不含期末损益结转凭证。",
        "",
        "## 一、题目",
        "",
    ]
    for qid, title, oral, hint, dims, sql, row_count in checked:
        lines += [
            f"### {qid}　{title}",
            "",
            f"**题目**：{oral}",
            "",
            f"**考察点**：{hint}",
            "",
            f"**维度**：{dims}",
            "",
        ]

    lines += ["## 二、参考答案（金标准 SQL）", ""]
    for qid, title, oral, hint, dims, sql, row_count in checked:
        lines += [
            f"### {qid}",
            "",
            "```sql",
            sql,
            "```",
            "",
            f"实测行数：{row_count} 行",
            "",
        ]

    out = Path(__file__).with_name("oral_questions_20.md")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n已写出 {out} | {len(checked)} 题")


if __name__ == "__main__":
    main()
