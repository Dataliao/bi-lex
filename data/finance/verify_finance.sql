-- ============================================================================
-- finance_v2 数据集自洽性校验
-- ============================================================================
-- 用法：mysql -h127.0.0.1 -P3306 -uroot -p finance_v2 < verify_finance.sql
-- 判定标准：所有检查项的「异常数」都必须为 0。
-- 分组：金额链路 / 结构 / 状态与流水 / 时间链 / 余额推导 / 外键 / 枚举
-- ============================================================================

USE `finance_v2`;

-- ---- 一、金额链路 ----
SELECT '01 凭证借贷合计≠凭证金额' AS 检查项, COUNT(*) AS 异常数 FROM (
  SELECT v.voucher_id
  FROM vouchers v
  JOIN (SELECT voucher_id, SUM(debit_amount) AS d, SUM(credit_amount) AS c
        FROM voucher_entries GROUP BY voucher_id) e ON e.voucher_id = v.voucher_id
  WHERE ABS(e.d - v.total_amount) > 0.01 OR ABS(e.c - v.total_amount) > 0.01
) t
UNION ALL
SELECT '02 分录借贷同时为正', COUNT(*) FROM voucher_entries
WHERE debit_amount > 0 AND credit_amount > 0
UNION ALL
SELECT '03 分录借贷同时为0', COUNT(*) FROM voucher_entries
WHERE debit_amount = 0 AND credit_amount = 0
UNION ALL
SELECT '04 分录金额为负', COUNT(*) FROM voucher_entries
WHERE debit_amount < 0 OR credit_amount < 0
UNION ALL
SELECT '05 凭证分录不足2行', COUNT(*) FROM (
  SELECT voucher_id FROM voucher_entries GROUP BY voucher_id HAVING COUNT(*) < 2
) t
UNION ALL
SELECT '06 凭证缺借方或缺贷方', COUNT(*) FROM (
  SELECT voucher_id FROM voucher_entries GROUP BY voucher_id
  HAVING SUM(debit_amount) = 0 OR SUM(credit_amount) = 0
) t

-- ---- 二、结构 ----
UNION ALL
SELECT '07 分录记入非末级科目', COUNT(*) FROM voucher_entries e
JOIN accounts a ON a.account_id = e.account_id WHERE a.is_leaf <> 1
UNION ALL
SELECT '08 一级科目parent非空', COUNT(*) FROM accounts WHERE level = 1 AND parent_id IS NOT NULL
UNION ALL
SELECT '09 二级科目parent为空', COUNT(*) FROM accounts WHERE level = 2 AND parent_id IS NULL
UNION ALL
SELECT '10 一级科目编号非4位', COUNT(*) FROM accounts WHERE level = 1 AND CHAR_LENGTH(account_code) <> 4
UNION ALL
SELECT '11 二级科目编号非6位', COUNT(*) FROM accounts WHERE level = 2 AND CHAR_LENGTH(account_code) <> 6
UNION ALL
SELECT '12 凭证号重复', COUNT(*) FROM (
  SELECT voucher_no FROM vouchers GROUP BY voucher_no HAVING COUNT(*) > 1
) t

-- ---- 三、状态与流水一致 ----
UNION ALL
SELECT '13 草稿带审核或记账人', COUNT(*) FROM vouchers
WHERE status = '草稿' AND (reviewer_id IS NOT NULL OR poster_id IS NOT NULL)
UNION ALL
SELECT '14 已审核/已记账缺审核人', COUNT(*) FROM vouchers
WHERE status IN ('已审核', '已记账') AND reviewer_id IS NULL
UNION ALL
SELECT '15 非已记账却有记账人', COUNT(*) FROM vouchers
WHERE status <> '已记账' AND poster_id IS NOT NULL
UNION ALL
SELECT '16 已记账缺审核流水', COUNT(*) FROM vouchers v
WHERE v.status = '已记账'
  AND NOT EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id AND l.action = '审核')
UNION ALL
SELECT '17 已记账缺记账流水', COUNT(*) FROM vouchers v
WHERE v.status = '已记账'
  AND NOT EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id AND l.action = '记账')
UNION ALL
SELECT '18 草稿却有审核记账流水', COUNT(*) FROM vouchers v
WHERE v.status = '草稿'
  AND EXISTS (SELECT 1 FROM voucher_audit_log l WHERE l.voucher_id = v.voucher_id)
UNION ALL
SELECT '19 审核人等于制单人', COUNT(*) FROM vouchers
WHERE reviewer_id IS NOT NULL AND reviewer_id = maker_id

-- ---- 四、时间链 ----
UNION ALL
SELECT '20 凭证日期越出所属期间', COUNT(*) FROM vouchers v
JOIN accounting_periods p ON p.period_id = v.period_id
WHERE v.voucher_date < p.start_date OR v.voucher_date > p.end_date
UNION ALL
SELECT '21 审核早于制单', COUNT(*) FROM vouchers v
JOIN voucher_audit_log a ON a.voucher_id = v.voucher_id AND a.action = '审核'
WHERE a.action_time < v.created_at
UNION ALL
SELECT '22 记账早于审核', COUNT(*) FROM vouchers v
JOIN voucher_audit_log a ON a.voucher_id = v.voucher_id AND a.action = '审核'
JOIN voucher_audit_log p ON p.voucher_id = v.voucher_id AND p.action = '记账'
WHERE p.action_time < a.action_time
UNION ALL
SELECT '23 存在未来时间', (
  SELECT COUNT(*) FROM (
    SELECT created_at AS t FROM vouchers UNION ALL
    SELECT action_time FROM voucher_audit_log
  ) x WHERE x.t > '2026-11-26 23:59:59'
)

-- ---- 五、余额推导 ----
UNION ALL
SELECT '24 本期借方发生额≠分录聚合', COUNT(*) FROM ledger_balances b
LEFT JOIN (
  SELECT v.period_id, e.account_id, SUM(e.debit_amount) AS d
  FROM voucher_entries e JOIN vouchers v ON v.voucher_id = e.voucher_id
  WHERE v.status = '已记账' GROUP BY v.period_id, e.account_id
) x ON x.period_id = b.period_id AND x.account_id = b.account_id
WHERE b.period_debit <> COALESCE(x.d, 0)
UNION ALL
SELECT '25 本期贷方发生额≠分录聚合', COUNT(*) FROM ledger_balances b
LEFT JOIN (
  SELECT v.period_id, e.account_id, SUM(e.credit_amount) AS c
  FROM voucher_entries e JOIN vouchers v ON v.voucher_id = e.voucher_id
  WHERE v.status = '已记账' GROUP BY v.period_id, e.account_id
) x ON x.period_id = b.period_id AND x.account_id = b.account_id
WHERE b.period_credit <> COALESCE(x.c, 0)
UNION ALL
SELECT '26 期末余额公式不成立', COUNT(*) FROM ledger_balances
WHERE (closing_debit - closing_credit) <>
      ((opening_debit - opening_credit) + (period_debit - period_credit))
UNION ALL
SELECT '27 期末借贷双向列示', COUNT(*) FROM ledger_balances
WHERE closing_debit > 0 AND closing_credit > 0
UNION ALL
SELECT '28 期初未承接上期期末', COUNT(*) FROM ledger_balances b
JOIN ledger_balances prev ON prev.period_id = b.period_id - 1 AND prev.account_id = b.account_id
WHERE b.opening_debit <> prev.closing_debit OR b.opening_credit <> prev.closing_credit
UNION ALL
SELECT '29 余额表未覆盖全部期间×末级科目', COUNT(*) FROM (
  SELECT p.period_id, a.account_id
  FROM accounting_periods p CROSS JOIN accounts a WHERE a.is_leaf = 1
) x LEFT JOIN ledger_balances b
  ON b.period_id = x.period_id AND b.account_id = x.account_id
WHERE b.balance_id IS NULL

-- ---- 六、外键孤儿行 ----
UNION ALL
SELECT '30 凭证period orphan', COUNT(*) FROM vouchers v
LEFT JOIN accounting_periods p ON p.period_id = v.period_id WHERE p.period_id IS NULL
UNION ALL
SELECT '31 分录account orphan', COUNT(*) FROM voucher_entries e
LEFT JOIN accounts a ON a.account_id = e.account_id WHERE a.account_id IS NULL
UNION ALL
SELECT '32 分录department orphan', COUNT(*) FROM voucher_entries e
LEFT JOIN departments d ON d.department_id = e.department_id
WHERE e.department_id IS NOT NULL AND d.department_id IS NULL
UNION ALL
SELECT '33 余额account orphan', COUNT(*) FROM ledger_balances b
LEFT JOIN accounts a ON a.account_id = b.account_id WHERE a.account_id IS NULL
UNION ALL
SELECT '34 流水voucher orphan', COUNT(*) FROM voucher_audit_log l
LEFT JOIN vouchers v ON v.voucher_id = l.voucher_id WHERE v.voucher_id IS NULL

-- ---- 七、枚举与口径 ----
UNION ALL
SELECT '35 凭证状态枚举非法', COUNT(*) FROM vouchers
WHERE status NOT IN ('草稿', '已审核', '已记账', '已作废')
UNION ALL
SELECT '36 科目类别枚举非法', COUNT(*) FROM accounts
WHERE category NOT IN ('资产', '负债', '所有者权益', '成本', '损益')
UNION ALL
SELECT '37 余额方向枚举非法', COUNT(*) FROM accounts
WHERE balance_direction NOT IN ('借', '贷')
UNION ALL
SELECT '38 员工角色枚举非法', COUNT(*) FROM employees
WHERE role NOT IN ('制单人', '审核人', '记账人')
UNION ALL
SELECT '39 期间状态枚举非法', COUNT(*) FROM accounting_periods
WHERE period_status NOT IN ('已关闭', '已开启')
UNION ALL
SELECT '40 本位币币种不唯一', COUNT(*) FROM (
  SELECT is_base, COUNT(*) AS n FROM currencies WHERE is_base = 1
  GROUP BY is_base HAVING n <> 1
) t
UNION ALL
SELECT '41 非损益成本分录填部门', COUNT(*) FROM voucher_entries e
JOIN accounts a ON a.account_id = e.account_id
WHERE a.category NOT IN ('损益', '成本') AND e.department_id IS NOT NULL
UNION ALL
SELECT '42 已开启期间多于1个', COUNT(*) FROM (
  SELECT period_status, COUNT(*) AS n FROM accounting_periods WHERE period_status = '已开启'
  GROUP BY period_status HAVING n <> 1
) t;
