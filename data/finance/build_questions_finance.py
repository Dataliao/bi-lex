#!/usr/bin/env python
"""构建并实测财务域 NL2SQL 题集，实测通过后写出 questions_finance_v1.json。

金标准判定口径与 tools/scripts/smoke_questions.py 一致：
SQL 必须可执行、结果非空；expect_rows 取实测行数；LIMIT 题均带确定性次级排序。

用法：
    python data/finance/build_questions_finance.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engine.execute import execute  # noqa: E402

DIMS_SCHEMA = {
    "query_type": ["聚合统计", "TopN", "占比计算", "计数", "时间序列", "明细查询"],
    "aggregation": ["SUM", "COUNT", "COUNT_DISTINCT", "AVG", "多聚合", "条件聚合", "无"],
    "join": ["单表", "两表", "三表", "四表", "自关联"],
    "filter": ["无", "HAVING", "标量子查询", "相关子查询", "条件表达式", "EXISTS"],
    "time": ["无", "按年", "按月", "按季度"],
    "group_order": ["无分组", "单维分组", "多维分组", "分组+排序", "多维分组+排序", "分组+排序+LIMIT"],
}

# id, 问题, 金标准 SQL, 六维标签, subset, equiv_min_tables, value_alias_required
RAW: list[tuple] = [
    ("A01", "各凭证状态的凭证数量和金额合计分别是多少？请按凭证数降序排列。",
     "SELECT status AS 凭证状态, COUNT(*) AS 凭证数, SUM(total_amount) AS 金额合计 FROM vouchers GROUP BY status ORDER BY 凭证数 DESC",
     ("聚合统计", "多聚合", "单表", "无", "无", "分组+排序"), "单表", 1, True),
    ("A02", "各科目类别有多少个末级科目？请按数量降序排列。",
     "SELECT category AS 科目类别, COUNT(*) AS 末级科目数 FROM accounts WHERE is_leaf = 1 GROUP BY category ORDER BY 末级科目数 DESC",
     ("聚合统计", "COUNT", "单表", "条件表达式", "无", "分组+排序"), "单表", 1, True),
    ("A03", "收款凭证、付款凭证、转账凭证各有多少张？请按数量降序排列。",
     "SELECT t.type_name AS 凭证类型, COUNT(*) AS 凭证数 FROM vouchers v JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id GROUP BY t.type_name ORDER BY 凭证数 DESC",
     ("聚合统计", "COUNT", "两表", "无", "无", "分组+排序"), "多表", 2, True),
    ("A04", "每个部门各有多少名员工？请按人数降序排列。",
     "SELECT d.dept_name AS 部门, COUNT(*) AS 员工数 FROM employees e JOIN departments d ON d.department_id = e.department_id GROUP BY d.dept_name, d.dept_code ORDER BY 员工数 DESC, d.dept_code",
     ("聚合统计", "COUNT", "两表", "无", "无", "分组+排序"), "多表", 2, False),
    ("A05", "各种币种分别有多少条凭证明细分录？请按分录数降序排列。",
     "SELECT c.currency_name AS 币种, COUNT(*) AS 分录数 FROM voucher_entries e JOIN currencies c ON c.currency_id = e.currency_id GROUP BY c.currency_name ORDER BY 分录数 DESC",
     ("聚合统计", "COUNT", "两表", "无", "无", "分组+排序"), "多表", 2, False),
    ("A06", "已记账凭证一共有多少张？金额合计是多少？",
     "SELECT COUNT(*) AS 凭证数, SUM(total_amount) AS 金额合计 FROM vouchers WHERE status = '已记账'",
     ("聚合统计", "多聚合", "单表", "条件表达式", "无", "无分组"), "单表", 1, True),
    ("A07", "各年度分别生成了多少张凭证？请按年度升序排列。",
     "SELECT YEAR(voucher_date) AS 年度, COUNT(*) AS 凭证数 FROM vouchers GROUP BY YEAR(voucher_date) ORDER BY 年度",
     ("时间序列", "COUNT", "单表", "无", "按年", "分组+排序"), "单表", 1, False),
    ("A08", "手工录入和期末结转的凭证各有多少张？",
     "SELECT source AS 凭证来源, COUNT(*) AS 凭证数 FROM vouchers GROUP BY source ORDER BY 凭证数 DESC",
     ("聚合统计", "COUNT", "单表", "无", "无", "分组+排序"), "单表", 1, True),

    ("B01", "每个一级科目下面各有多少个末级科目？请按数量降序排列。",
     "SELECT p.account_name AS 一级科目, COUNT(c.account_id) AS 末级科目数 FROM accounts p LEFT JOIN accounts c ON c.parent_id = p.account_id AND c.is_leaf = 1 WHERE p.level = 1 GROUP BY p.account_name, p.account_code HAVING COUNT(c.account_id) > 0 ORDER BY 末级科目数 DESC, p.account_code",
     ("计数", "COUNT", "自关联", "HAVING", "无", "分组+排序"), "多表", 2, False),
    ("B02", "按一级科目汇总，各科目的本期借方发生额合计是多少？请按合计降序排列。",
     "SELECT p.account_name AS 一级科目, SUM(b.period_debit) AS 借方发生额合计 FROM accounts p JOIN accounts c ON c.parent_id = p.account_id AND c.is_leaf = 1 JOIN ledger_balances b ON b.account_id = c.account_id GROUP BY p.account_name ORDER BY 借方发生额合计 DESC",
     ("聚合统计", "SUM", "三表", "条件表达式", "无", "分组+排序"), "多表", 3, False),
    ("B03", "2026年10月，「银行存款」下各末级科目的期末借方余额分别是多少？请按余额降序排列。",
     "SELECT c.account_name AS 末级科目, b.closing_debit AS 期末借方余额 FROM accounts p JOIN accounts c ON c.parent_id = p.account_id AND c.is_leaf = 1 JOIN ledger_balances b ON b.account_id = c.account_id WHERE p.account_name = '银行存款' AND b.period_id = 34 ORDER BY b.closing_debit DESC",
     ("明细查询", "无", "三表", "条件表达式", "按月", "无分组"), "多表", 3, True),
    ("B04", "成本类科目中，名称含「人工」的二级科目有哪些？请给出科目名称和所属一级科目。",
     "SELECT c.account_name AS 二级科目, p.account_name AS 一级科目 FROM accounts c JOIN accounts p ON p.account_id = c.parent_id WHERE p.category = '成本' AND c.account_name LIKE '%人工%' ORDER BY c.account_code",
     ("明细查询", "无", "自关联", "条件表达式", "无", "无分组"), "多表", 2, True),
    ("B05", "2025年12月，管理费用下各二级科目的本期借方发生额是多少？请按发生额降序排列。",
     "SELECT c.account_name AS 费用科目, SUM(b.period_debit) AS 本期借方发生额 FROM accounts p JOIN accounts c ON c.parent_id = p.account_id JOIN ledger_balances b ON b.account_id = c.account_id JOIN accounting_periods per ON per.period_id = b.period_id WHERE p.account_name = '管理费用' AND per.fiscal_year = 2025 AND per.month = 12 GROUP BY c.account_name ORDER BY 本期借方发生额 DESC",
     ("聚合统计", "SUM", "四表", "条件表达式", "按月", "分组+排序"), "多表", 4, True),
    ("B06", "各科目类别中，余额方向为「借」和「贷」的末级科目各有多少个？",
     "SELECT category AS 科目类别, SUM(CASE WHEN balance_direction = '借' THEN 1 ELSE 0 END) AS 借方科目数, SUM(CASE WHEN balance_direction = '贷' THEN 1 ELSE 0 END) AS 贷方科目数 FROM accounts WHERE is_leaf = 1 GROUP BY category ORDER BY category",
     ("聚合统计", "条件聚合", "单表", "条件表达式", "无", "单维分组"), "单表", 1, True),

    ("C01", "每个季度的凭证数量分别是多少？请按季度升序排列。",
     "SELECT p.quarter AS 季度, COUNT(*) AS 凭证数 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id GROUP BY p.quarter ORDER BY p.quarter",
     ("时间序列", "COUNT", "两表", "无", "按季度", "分组+排序"), "多表", 2, False),
    ("C02", "2025年各月的凭证金额合计是多少？请按月份升序排列。",
     "SELECT p.period_code AS 期间, SUM(v.total_amount) AS 金额合计 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id WHERE p.fiscal_year = 2025 GROUP BY p.period_code ORDER BY p.period_code",
     ("时间序列", "SUM", "两表", "条件表达式", "按月", "分组+排序"), "多表", 2, False),
    ("C03", "各会计期间的期初贷方余额合计是多少？请按期间编码升序排列。",
     "SELECT p.period_code AS 期间, SUM(b.opening_credit) AS 期初贷方余额合计 FROM ledger_balances b JOIN accounting_periods p ON p.period_id = b.period_id GROUP BY p.period_code ORDER BY p.period_code",
     ("时间序列", "SUM", "两表", "无", "按月", "分组+排序"), "多表", 2, False),
    ("C04", "一共有多少个已关闭的会计期间？",
     "SELECT COUNT(*) AS 已关闭期间数 FROM accounting_periods WHERE period_status = '已关闭'",
     ("计数", "COUNT", "单表", "条件表达式", "无", "无分组"), "单表", 1, True),
    ("C05", "2026年各凭证类型分别有多少张凭证？请按凭证数降序排列。",
     "SELECT p.fiscal_year AS 年度, t.type_name AS 凭证类型, COUNT(*) AS 凭证数 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id WHERE p.fiscal_year = 2026 GROUP BY p.fiscal_year, t.type_name, t.type_code ORDER BY 凭证数 DESC, t.type_code",
     ("聚合统计", "COUNT", "三表", "条件表达式", "按年", "多维分组+排序"), "多表", 3, True),
    ("C06", "各期间在最后一天生成的凭证有多少张？请按期间编码升序排列。",
     "SELECT p.period_code AS 期间, COUNT(*) AS 月末凭证数 FROM vouchers v JOIN accounting_periods p ON p.period_id = v.period_id WHERE v.voucher_date = p.end_date GROUP BY p.period_code ORDER BY p.period_code",
     ("时间序列", "COUNT", "两表", "条件表达式", "按月", "分组+排序"), "多表", 2, False),

    ("D01", "2026年10月期末借方余额最高的5个科目是哪些？请列出科目名称和余额。",
     "SELECT a.account_name AS 科目, b.closing_debit AS 期末借方余额 FROM ledger_balances b JOIN accounts a ON a.account_id = b.account_id WHERE b.period_id = 34 AND b.closing_debit > 0 ORDER BY b.closing_debit DESC, a.account_code LIMIT 5",
     ("TopN", "无", "两表", "条件表达式", "按月", "分组+排序+LIMIT"), "多表", 2, False),
    ("D02", "2026年10月各科目类别的期末净余额是多少？请按净余额降序排列。",
     "SELECT a.category AS 科目类别, SUM(b.closing_debit - b.closing_credit) AS 期末净余额 FROM ledger_balances b JOIN accounts a ON a.account_id = b.account_id WHERE b.period_id = 34 GROUP BY a.category ORDER BY 期末净余额 DESC",
     ("聚合统计", "SUM", "两表", "无", "按月", "分组+排序"), "多表", 2, True),
    ("D03", "2026年10月有多少个末级科目本期没有任何发生额？",
     "SELECT COUNT(*) AS 无发生额科目数 FROM ledger_balances WHERE period_id = 34 AND period_debit = 0 AND period_credit = 0",
     ("计数", "COUNT", "单表", "条件表达式", "按月", "无分组"), "单表", 1, False),
    ("D04", "「累计折旧」科目各期的期末贷方余额是多少？请按期间编码升序排列。",
     "SELECT p.period_code AS 期间, b.closing_credit AS 期末贷方余额 FROM ledger_balances b JOIN accounts a ON a.account_id = b.account_id JOIN accounting_periods p ON p.period_id = b.period_id WHERE a.account_name = '累计折旧' ORDER BY p.period_code",
     ("时间序列", "无", "三表", "条件表达式", "按月", "无分组"), "多表", 3, True),
    ("D05", "2026年10月，「应收账款」下各末级科目的期末净额是多少？请按净额降序排列。",
     "SELECT c.account_name AS 末级科目, b.closing_debit - b.closing_credit AS 期末净额 FROM accounts p JOIN accounts c ON c.parent_id = p.account_id JOIN ledger_balances b ON b.account_id = c.account_id WHERE p.account_name = '应收账款' AND b.period_id = 34 ORDER BY 期末净额 DESC",
     ("聚合统计", "无", "三表", "条件表达式", "按月", "分组+排序"), "多表", 3, True),
    ("D06", "2026年10月期末余额在贷方的末级科目有多少个？",
     "SELECT COUNT(*) AS 贷方余额科目数 FROM ledger_balances WHERE period_id = 34 AND closing_credit > 0",
     ("计数", "COUNT", "单表", "条件表达式", "按月", "无分组"), "单表", 1, False),

    ("E01", "分录行数超过3行的凭证有多少张？",
     "SELECT COUNT(*) AS 分录较多凭证数 FROM (SELECT voucher_id FROM voucher_entries GROUP BY voucher_id HAVING COUNT(*) > 3) t",
     ("计数", "COUNT", "单表", "HAVING", "无", "无分组"), "单表", 1, False),
    ("E02", "金额最高的5张凭证是哪些？请列出凭证号、金额和状态。",
     "SELECT voucher_no AS 凭证号, total_amount AS 金额, status AS 状态 FROM vouchers ORDER BY total_amount DESC, voucher_no LIMIT 5",
     ("TopN", "无", "单表", "无", "无", "分组+排序+LIMIT"), "单表", 1, False),
    ("E03", "已记账且审核人不同于制单人的凭证有多少张？",
     "SELECT COUNT(*) AS 凭证数 FROM vouchers WHERE reviewer_id IS NOT NULL AND reviewer_id <> maker_id AND status = '已记账'",
     ("计数", "COUNT", "单表", "条件表达式", "无", "无分组"), "单表", 1, True),
    ("E04", "三种凭证类型各自的平均分录行数是多少？请保留两位小数并按平均分录数降序排列。",
     "SELECT t.type_name AS 凭证类型, ROUND(AVG((SELECT COUNT(*) FROM voucher_entries e WHERE e.voucher_id = v.voucher_id)), 2) AS 平均分录数 FROM vouchers v JOIN voucher_types t ON t.voucher_type_id = v.voucher_type_id GROUP BY t.type_name ORDER BY 平均分录数 DESC",
     ("聚合统计", "AVG", "两表", "相关子查询", "无", "分组+排序"), "多表", 2, True),
    ("E05", "有审核流水但没有记账流水的凭证有多少张？",
     "SELECT COUNT(*) AS 只审核未记账凭证数 FROM vouchers v WHERE v.status = '已审核' AND EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id AND l.action = '审核') AND NOT EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id AND l.action = '记账')",
     ("计数", "COUNT", "单表", "EXISTS", "无", "无分组"), "单表", 1, True),
    ("E06", "已记账凭证中，各部门承担的费用金额合计是多少？请列出金额最高的10个部门。",
     "SELECT d.dept_name AS 部门, ROUND(SUM(e.debit_amount), 2) AS 费用合计 FROM voucher_entries e JOIN accounts a ON a.account_id = e.account_id JOIN departments d ON d.department_id = e.department_id JOIN vouchers v ON v.voucher_id = e.voucher_id WHERE a.category = '损益' AND v.status = '已记账' GROUP BY d.dept_name, d.dept_code ORDER BY 费用合计 DESC, d.dept_code LIMIT 10",
     ("TopN", "SUM", "四表", "条件表达式", "无", "分组+排序+LIMIT"), "多表", 4, True),
    ("E07", "资产类科目中余额方向为「贷」的科目有哪些？列出它们在2026年10月的期末贷方余额。",
     "SELECT a.account_name AS 科目, b.closing_credit AS 期末贷方余额 FROM accounts a JOIN ledger_balances b ON b.account_id = a.account_id WHERE a.category = '资产' AND a.balance_direction = '贷' AND b.period_id = 34",
     ("明细查询", "无", "两表", "条件表达式", "按月", "无分组"), "多表", 2, True),
    ("E08", "每位制单人各制单多少张凭证、金额合计多少？请按凭证数降序排列。",
     "SELECT e.emp_name AS 制单人, COUNT(*) AS 凭证数, ROUND(SUM(v.total_amount), 2) AS 金额合计 FROM vouchers v JOIN employees e ON e.employee_id = v.maker_id GROUP BY e.emp_name, e.emp_no ORDER BY 凭证数 DESC, e.emp_no",
     ("聚合统计", "多聚合", "两表", "无", "无", "多维分组+排序"), "多表", 2, False),
    ("E09", "哪些期间的已记账凭证借贷发生额是平衡的？请列出期间、借方合计和贷方合计。",
     "SELECT p.period_code AS 期间, SUM(e.debit_amount) AS 借方合计, SUM(e.credit_amount) AS 贷方合计 FROM voucher_entries e JOIN vouchers v ON v.voucher_id = e.voucher_id JOIN accounting_periods p ON p.period_id = v.period_id WHERE v.status = '已记账' GROUP BY p.period_code HAVING ABS(SUM(e.debit_amount) - SUM(e.credit_amount)) < 0.01 ORDER BY p.period_code",
     ("聚合统计", "多聚合", "三表", "HAVING", "按月", "分组+排序"), "多表", 3, True),
    ("E10", "2026年10月净余额比期初增长最多的5个科目是哪些？请列出科目名称和增长额。",
     "SELECT a.account_name AS 科目, b.closing_debit - b.closing_credit - (b.opening_debit - b.opening_credit) AS 净增长额 FROM ledger_balances b JOIN accounts a ON a.account_id = b.account_id WHERE b.period_id = 34 ORDER BY 净增长额 DESC, a.account_code LIMIT 5",
     ("TopN", "无", "两表", "无", "按月", "分组+排序+LIMIT"), "多表", 2, False),
]


def main() -> None:
    questions = []
    failures = []
    for qid, question, sql, dims, subset, min_tables, alias in RAW:
        result = execute(sql)
        if not result.ok:
            failures.append(f"{qid} 执行失败：{result.error_message[:160]}")
            continue
        if not result.rows:
            failures.append(f"{qid} 结果为空")
            continue
        questions.append({
            "id": qid,
            "question": question,
            "sql": sql,
            "expect_rows": len(result.rows),
            "dims": dict(zip(DIMS_SCHEMA.keys(), dims)),
            "subset": subset,
            "equiv_min_tables": min_tables,
            "value_alias_required": alias,
        })
        print(f"{qid}  {len(result.rows):>4} 行  {question[:34]}")

    if failures:
        for line in failures:
            print("FAIL:", line)
        raise SystemExit(1)

    payload = {
        "db": "finance_v2",
        "dialect": "mysql",
        "source": "data/finance/财务数据集设计说明",
        "note": ("通用公司财务（总账/凭证/科目）数据集配套题集，共 36 道。"
                 "10 表 / 28,470 行；金标准 SQL 全部实测可执行、结果非空；"
                 "expect_rows 为实测行数；LIMIT 题均带确定性次级排序以避免末位并列。"
                 "余额类题目口径：余额表只统计 status='已记账' 的凭证，不含期末损益结转。"),
        "dims_schema": DIMS_SCHEMA,
        "questions": questions,
    }
    out = Path(__file__).with_name("questions_finance_v1.json")
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n已写出 {out} | {len(questions)} 题")


if __name__ == "__main__":
    main()
