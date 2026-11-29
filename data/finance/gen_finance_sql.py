#!/usr/bin/env python
"""生成通用公司财务（总账 / 凭证 / 科目）数据集 SQL。

输出：建库 → 建表 → 批量 INSERT → 最后统一加外键 → 尾部校验口径说明。
固定随机种子，结果可复现。金额一律以「分」计算后再转元，避免浮点累计误差。

用法：
    python data/finance/gen_finance_sql.py --db finance_v2 --vouchers 5000
"""

from __future__ import annotations

import argparse
import random
from collections import defaultdict
from decimal import Decimal
from datetime import date, datetime, time, timedelta
from pathlib import Path

SEED = 20261126
BATCH = 200
NOW = date(2026, 11, 26)
NOW_DT = datetime(2026, 11, 26, 23, 0, 0)

# (编码, 名称, 类别, 余额方向, 子科目列表)。末级 = 无子科目。
ACCOUNT_TREE = [
    ("1001", "库存现金", "资产", "借", []),
    ("1002", "银行存款", "资产", "借", [
        ("100201", "工商银行存款", "资产", "借", []),
        ("100202", "建设银行存款", "资产", "借", []),
        ("100203", "招商银行存款", "资产", "借", []),
    ]),
    ("1122", "应收账款", "资产", "借", [
        ("112201", "国内客户应收", "资产", "借", []),
        ("112202", "海外客户应收", "资产", "借", []),
    ]),
    ("1123", "预付账款", "资产", "借", []),
    ("1221", "其他应收款", "资产", "借", [
        ("122101", "员工借款", "资产", "借", []),
        ("122102", "押金保证金", "资产", "借", []),
    ]),
    ("1405", "库存商品", "资产", "借", [
        ("140501", "原材料", "资产", "借", []),
        ("140502", "产成品", "资产", "借", []),
    ]),
    ("1601", "固定资产", "资产", "借", [
        ("160101", "房屋建筑物", "资产", "借", []),
        ("160102", "机器设备", "资产", "借", []),
        ("160103", "办公设备", "资产", "借", []),
    ]),
    ("1602", "累计折旧", "资产", "贷", []),
    ("2001", "短期借款", "负债", "贷", []),
    ("2202", "应付账款", "负债", "贷", [
        ("220201", "国内供应商应付", "负债", "贷", []),
        ("220202", "海外供应商应付", "负债", "贷", []),
    ]),
    ("2211", "应付职工薪酬", "负债", "贷", [
        ("221101", "应付工资", "负债", "贷", []),
        ("221102", "应付社保公积金", "负债", "贷", []),
    ]),
    ("2221", "应交税费", "负债", "贷", [
        ("222101", "应交增值税", "负债", "贷", []),
        ("222102", "应交所得税", "负债", "贷", []),
    ]),
    ("2241", "其他应付款", "负债", "贷", []),
    ("4001", "实收资本", "所有者权益", "贷", []),
    ("4103", "本年利润", "所有者权益", "贷", []),
    ("5001", "生产成本", "成本", "借", [
        ("500101", "直接材料", "成本", "借", []),
        ("500102", "直接人工", "成本", "借", []),
        ("500103", "制造费用", "成本", "借", []),
    ]),
    ("6001", "主营业务收入", "损益", "贷", [
        ("600101", "产品销售收入", "损益", "贷", []),
        ("600102", "服务收入", "损益", "贷", []),
    ]),
    ("6051", "其他业务收入", "损益", "贷", []),
    ("6401", "主营业务成本", "损益", "借", []),
    ("6403", "税金及附加", "损益", "借", []),
    ("6601", "销售费用", "损益", "借", [
        ("660101", "销售职工薪酬", "损益", "借", []),
        ("660102", "销售差旅费", "损益", "借", []),
        ("660103", "广告宣传费", "损益", "借", []),
        ("660104", "运输费", "损益", "借", []),
    ]),
    ("6602", "管理费用", "损益", "借", [
        ("660201", "管理职工薪酬", "损益", "借", []),
        ("660202", "管理差旅费", "损益", "借", []),
        ("660203", "办公费", "损益", "借", []),
        ("660204", "业务招待费", "损益", "借", []),
        ("660205", "折旧费", "损益", "借", []),
    ]),
    ("6603", "财务费用", "损益", "借", [
        ("660301", "利息支出", "损益", "借", []),
        ("660302", "手续费", "损益", "借", []),
        ("660303", "汇兑损益", "损益", "借", []),
    ]),
    ("6711", "营业外支出", "损益", "借", []),
]

DEPARTMENTS = [
    ("101", "总经办", None), ("102", "财务部", None), ("103", "市场部", None),
    ("104", "销售部", None), ("105", "技术部", None), ("106", "行政部", None),
    ("10101", "战略组", "101"), ("10102", "审计组", "101"),
    ("10201", "会计核算组", "102"), ("10202", "资金组", "102"),
    ("10301", "品牌组", "103"), ("10302", "推广组", "103"),
    ("10401", "华东销售组", "104"), ("10402", "华南销售组", "104"),
    ("10501", "研发组", "105"), ("10502", "运维组", "105"),
    ("10601", "人事组", "106"), ("10602", "后勤组", "106"),
]

SURNAMES = "王李张刘陈杨黄赵周吴徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾"
GIVEN = ["子涵", "志强", "晓明", "雨欣", "建国", "思远", "佳怡", "文博", "静怡", "浩然",
         "一诺", "伟民", "秀英", "俊杰", "雅婷", "天佑", "慧敏", "泽宇", "丽华", "嘉豪"]

CURRENCIES = [
    ("CNY", "人民币", "1.0000", 1), ("USD", "美元", "7.1200", 0),
    ("EUR", "欧元", "7.7500", 0), ("HKD", "港币", "0.9100", 0),
    ("JPY", "日元", "0.0480", 0),
]
VOUCHER_TYPES = [("SK", "收款凭证", "收"), ("FK", "付款凭证", "付"), ("ZS", "转账凭证", "转")]


def q(value: object) -> str:
    """SQL 字符串字面量：反斜杠与单引号转义。"""
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def money(cents: int) -> str:
    return f"{cents / 100:.2f}"


def flatten_accounts() -> tuple[list[tuple], set[int]]:
    """展开科目树，返回 (科目行, 末级科目ID集合)。ID 按编码顺序确定。"""
    rows: list[tuple] = []
    leaf_ids: set[int] = set()

    def walk(node: tuple, parent_id: int | None, level: int) -> None:
        code, name, category, direction, children = node
        account_id = len(rows) + 1
        is_leaf = 0 if children else 1
        rows.append((account_id, code, name, parent_id, level, category, direction,
                     is_leaf, 1, "2024-01-01 00:00:00"))
        if is_leaf:
            leaf_ids.add(account_id)
        for child in children:
            walk(child, account_id, level + 1)

    for top in ACCOUNT_TREE:
        walk(top, None, 1)
    return rows, leaf_ids


def build_periods() -> list[tuple]:
    rows = []
    period_id = 1
    year, month = 2024, 1
    while (year, month) <= (2026, 11):
        start = date(year, month, 1)
        end = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        status = "已开启" if (year, month) == (2026, 11) else "已关闭"
        rows.append((period_id, f"{year}-{month:02d}", year, month, (month - 1) // 3 + 1,
                     start.isoformat(), end.isoformat(), status, "2024-01-01 00:00:00"))
        period_id += 1
        month += 1
        if month == 13:
            month, year = 1, year + 1
    return rows


def build_departments(rnd: random.Random) -> list[tuple]:
    rows, code_to_id = [], {}
    for code, name, parent_code in DEPARTMENTS:
        dept_id = len(rows) + 1
        manager = rnd.choice(GIVEN) + "经理"
        rows.append((dept_id, code, name, code_to_id.get(parent_code),
                     1 if parent_code is None else 2, manager, 1, "2024-01-01 00:00:00"))
        code_to_id[code] = dept_id
    return rows


def build_employees(rnd: random.Random, dept_ids: list[int]) -> list[tuple]:
    rows = []
    roles = ["制单人"] * 30 + ["审核人"] * 15 + ["记账人"] * 15
    for index, role in enumerate(roles, start=1):
        name = rnd.choice(SURNAMES) + rnd.choice(GIVEN)
        rows.append((index, f"E{index:04d}", name, rnd.choice(dept_ids), role,
                     "在职" if rnd.random() < 0.92 else "离职",
                     f"{rnd.randint(2018, 2025)}-{rnd.randint(1, 12):02d}-01"))
    return rows


def pick_amount(rnd: random.Random, low: int, high: int, mode: int) -> int:
    """三角分布，返回分。"""
    return int(rnd.triangular(low, high, mode))


def build_vouchers(
    rnd: random.Random, periods: list[tuple], accounts: list[tuple], leaf_ids: set[int],
    departments: list[tuple], employees: list[tuple],
    voucher_count: int,
) -> tuple[list[tuple], list[tuple], list[tuple]]:
    account_by_id = {row[0]: row for row in accounts}
    leaf_by_id = {aid: account_by_id[aid] for aid in leaf_ids}
    codes = {aid: row[1] for aid, row in leaf_by_id.items()}

    def pool(prefix: tuple[str, ...], category: tuple[str, ...] | None = None) -> list[int]:
        out = []
        for aid in leaf_ids:
            code = codes[aid]
            if code.startswith(prefix) and (category is None or leaf_by_id[aid][5] in category):
                out.append(aid)
        return out

    debit_cash = pool(("1001", "1002"))
    debit_receivable = pool(("1122",))
    credit_income = pool(("6001", "6051"))
    debit_expense = pool(("6601", "6602", "6603", "6401", "6403", "6711"))
    debit_asset = pool(("1405", "1601", "1123", "1221"))
    credit_payable = pool(("2202", "2211", "2221", "2241"))
    credit_depreciation = pool(("1602",))
    debit_cost = pool(("5001",))
    credit_equity = pool(("4001", "4103", "2001"))

    dept_ids = [row[0] for row in departments]
    maker_ids = [row[0] for row in employees if row[4] == "制单人"]
    reviewer_ids = [row[0] for row in employees if row[4] == "审核人"]
    poster_ids = [row[0] for row in employees if row[4] == "记账人"]

    # 期间权重：业务逐月增长，季末/年末冲量
    period_weights = []
    for row in periods:
        month = row[3]
        weight = 0.75 + 0.018 * row[0]
        if month in (3, 6, 9, 12):
            weight *= 1.35
        period_weights.append(weight)

    vouchers: list[tuple] = []
    entries: list[tuple] = []
    audits: list[tuple] = []
    serial: dict[tuple[int, int], int] = defaultdict(int)
    audit_id = 1

    for index in range(1, voucher_count + 1):
        period_pos = rnd.choices(range(len(periods)), weights=period_weights, k=1)[0]
        period = periods[period_pos]
        period_id, period_code, year, month = period[0], period[1], period[2], period[3]

        # 月初 1-5 / 月末 25-末 为高峰
        if month == 12:
            last_day = date(year + 1, 1, 1) - timedelta(days=1)
        else:
            last_day = date(year, month + 1, 1) - timedelta(days=1)
        # 当前期间不得生成晚于数据截止日的日期
        max_day = min(last_day.day, NOW.day) if (year, month) == (2026, 11) else last_day.day
        day = rnd.choices(
            [rnd.randint(1, 5), rnd.randint(6, 24), rnd.randint(25, max_day)],
            weights=[4, 3, 5], k=1,
        )[0]
        voucher_date = date(year, month, min(day, last_day.day))

        vtype_id = rnd.choices([1, 2, 3], weights=[2, 4, 5], k=1)[0]
        prefix = VOUCHER_TYPES[vtype_id - 1][2]
        serial[(period_id, vtype_id)] += 1
        voucher_no = f"{prefix}-{year}{month:02d}-{serial[(period_id, vtype_id)]:04d}"

        status = rnd.choices(["草稿", "已审核", "已记账", "已作废"], weights=[8, 12, 76, 4], k=1)[0]
        maker_id = rnd.choice(maker_ids)
        reviewer_id = rnd.choice([x for x in reviewer_ids if x != maker_id]) if status != "草稿" else None
        poster_id = rnd.choice(poster_ids) if status == "已记账" else None
        source = "期末结转" if rnd.random() < 0.08 else "手工录入"

        created_dt = datetime.combine(voucher_date, time(rnd.randint(8, 18), rnd.randint(0, 59)))
        created_at = created_dt.isoformat(sep=" ")
        audit_at = None
        post_at = None
        audit_dt = created_dt
        if reviewer_id:
            audit_dt = min(created_dt + timedelta(hours=rnd.randint(1, 72)), NOW_DT)
            audit_at = audit_dt.isoformat(sep=" ")
        if poster_id:
            post_dt = min(audit_dt + timedelta(hours=rnd.randint(1, 120)), NOW_DT)
            post_at = post_dt.isoformat(sep=" ")

        # 生成借贷分录（单位：分）
        if vtype_id == 1:  # 收款：借货币资金，贷应收/收入
            debit_pool, credit_pool = debit_cash, debit_receivable + credit_income
            summary = "收到客户货款" if rnd.random() < 0.6 else "收到服务款项"
            debit_range = (20000, 800000, 90000)
        elif vtype_id == 2:  # 付款：借费用/资产/应付，贷货币资金
            debit_pool, credit_pool = debit_expense + debit_asset + credit_payable, debit_cash
            summary = rnd.choice(["支付日常费用", "采购原材料付款", "支付供应商货款", "支付职工薪酬"])
            debit_range = (5000, 500000, 45000)
        else:  # 转账：借费用/成本/资产，贷应付/折旧/权益
            debit_pool = debit_expense + debit_cost + debit_asset + debit_receivable
            credit_pool = credit_payable + credit_depreciation + credit_equity
            summary = rnd.choice(["计提本月费用", "结转生产成本", "计提固定资产折旧", "内部往来转账"])
            debit_range = (3000, 300000, 25000)

        n_lines = rnd.choices([2, 3, 4], weights=[50, 35, 15], k=1)[0]
        n_debit = 1 if n_lines == 2 else rnd.choices([1, 2], weights=[6, 4], k=1)[0]
        n_credit = n_lines - n_debit

        debit_items = []
        for _ in range(n_debit):
            aid = rnd.choice(debit_pool)
            amount = pick_amount(rnd, *debit_range)
            account = leaf_by_id[aid]
            dept = rnd.choice(dept_ids) if account[5] in ("损益", "成本") else None
            debit_items.append([aid, dept, amount])
        total = sum(item[2] for item in debit_items)

        credit_items = []
        for i in range(n_credit):
            aid = rnd.choice(credit_pool)
            if i == n_credit - 1:
                amount = total - sum(item[2] for item in credit_items)
            else:
                amount = min(total - sum(item[2] for item in credit_items) - (n_credit - i - 1) * 100,
                             pick_amount(rnd, *debit_range))
            amount = max(amount, 100)
            account = leaf_by_id[aid]
            dept = rnd.choice(dept_ids) if account[5] in ("损益", "成本") else None
            credit_items.append([aid, dept, amount])
        # 差额统一落在第一条贷方：保证严格平衡
        credit_items[0][2] = total - sum(item[2] for item in credit_items[1:])
        if credit_items[0][2] <= 0:
            continue  # 极端舍入，跳过这张凭证

        line_no = 1
        for aid, dept, amount in debit_items:
            currency_id = 1 if rnd.random() < 0.97 else rnd.randint(2, 5)
            entries.append((len(entries) + 1, index, line_no, aid, summary, money(amount), "0.00",
                            dept, currency_id, created_at))
            line_no += 1
        for aid, dept, amount in credit_items:
            currency_id = 1 if rnd.random() < 0.97 else rnd.randint(2, 5)
            entries.append((len(entries) + 1, index, line_no, aid, summary, "0.00", money(amount),
                            dept, currency_id, created_at))
            line_no += 1

        vouchers.append((index, voucher_no, period_id, vtype_id, voucher_date.isoformat(),
                         summary, maker_id, reviewer_id, poster_id, status, money(total),
                         rnd.randint(0, 5), source, created_at))

        if reviewer_id:
            audits.append((audit_id, index, "审核", reviewer_id, audit_at, "凭证审核通过"))
            audit_id += 1
        if poster_id:
            audits.append((audit_id, index, "记账", poster_id, post_at, "凭证记账完成"))
            audit_id += 1

    # 重排凭证ID（跳过 continue 的情况后序号仍连续，无需处理）
    return vouchers, entries, audits


def build_balances(
    periods: list[tuple], leaf_ids: set[int], entries: list[tuple],
    vouchers: list[tuple],
) -> list[tuple]:
    """余额由已记账凭证的分录聚合，期初=上期期末，借贷净额单向列示。"""
    voucher_status = {row[0]: row[9] for row in vouchers}
    voucher_period = {row[0]: row[2] for row in vouchers}
    by_period: dict[int, dict[int, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for row in entries:
        voucher_id, account_id = row[1], row[3]
        debit, credit = int(Decimal(row[5]) * 100), int(Decimal(row[6]) * 100)
        if voucher_status.get(voucher_id) != "已记账":
            continue
        cell = by_period[voucher_period[voucher_id]][account_id]
        cell[0] += debit
        cell[1] += credit

    balances = []
    previous: dict[int, tuple[int, int]] = {aid: (0, 0) for aid in leaf_ids}
    for period in periods:
        period_id = period[0]
        for aid in sorted(leaf_ids):
            opening_debit, opening_credit = previous[aid]
            period_debit, period_credit = by_period[period_id][aid]
            net = opening_debit - opening_credit + period_debit - period_credit
            closing_debit, closing_credit = (net, 0) if net >= 0 else (0, -net)
            balances.append((len(balances) + 1, period_id, aid, money(opening_debit),
                             money(opening_credit), money(period_debit), money(period_credit),
                             money(closing_debit), money(closing_credit)))
            previous[aid] = (closing_debit, closing_credit)
    return balances


DDL = """
CREATE DATABASE IF NOT EXISTS `{db}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `{db}`;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;
SET SQL_MODE = 'NO_AUTO_VALUE_ON_ZERO';
SET time_zone = '+08:00';

DROP TABLE IF EXISTS `voucher_audit_log`;
DROP TABLE IF EXISTS `ledger_balances`;
DROP TABLE IF EXISTS `voucher_entries`;
DROP TABLE IF EXISTS `vouchers`;
DROP TABLE IF EXISTS `employees`;
DROP TABLE IF EXISTS `departments`;
DROP TABLE IF EXISTS `currencies`;
DROP TABLE IF EXISTS `voucher_types`;
DROP TABLE IF EXISTS `accounts`;
DROP TABLE IF EXISTS `accounting_periods`;

CREATE TABLE `accounting_periods` (
  `period_id`    INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '会计期间ID',
  `period_code`  VARCHAR(7)   NOT NULL COMMENT '期间编码，如 2024-01',
  `fiscal_year`  SMALLINT     NOT NULL COMMENT '会计年度',
  `month`        TINYINT      NOT NULL COMMENT '月份1-12',
  `quarter`      TINYINT      NOT NULL COMMENT '季度1-4',
  `start_date`   DATE         NOT NULL COMMENT '期间起始日',
  `end_date`     DATE         NOT NULL COMMENT '期间截止日',
  `period_status` VARCHAR(10) NOT NULL COMMENT '期间状态：已关闭/已开启；已开启为当前期',
  `created_at`   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`period_id`),
  UNIQUE KEY `uk_periods_code` (`period_code`),
  KEY `idx_periods_year_month` (`fiscal_year`, `month`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='会计期间表';

CREATE TABLE `accounts` (
  `account_id`   INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '科目ID',
  `account_code` VARCHAR(20)  NOT NULL COMMENT '科目编码：一级4位，二级6位',
  `account_name` VARCHAR(60)  NOT NULL COMMENT '科目名称',
  `parent_id`    INT UNSIGNED NULL DEFAULT NULL COMMENT '上级科目ID；一级科目为NULL',
  `level`        TINYINT      NOT NULL DEFAULT 1 COMMENT '科目层级：1一级 2二级',
  `category`     VARCHAR(20)  NOT NULL COMMENT '科目类别：资产/负债/所有者权益/成本/损益',
  `balance_direction` VARCHAR(4) NOT NULL COMMENT '余额方向：借/贷；累计折旧为贷方备抵',
  `is_leaf`      TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '是否末级科目：1是 0否；分录只允许记末级科目',
  `is_active`    TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '是否启用',
  `created_at`   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`account_id`),
  UNIQUE KEY `uk_accounts_code` (`account_code`),
  KEY `idx_accounts_parent` (`parent_id`),
  KEY `idx_accounts_category` (`category`),
  KEY `idx_accounts_leaf` (`is_leaf`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='会计科目表（两级，自关联）';

CREATE TABLE `departments` (
  `department_id` INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '部门ID',
  `dept_code`     VARCHAR(12)  NOT NULL COMMENT '部门编码',
  `dept_name`     VARCHAR(40)  NOT NULL COMMENT '部门名称',
  `parent_id`     INT UNSIGNED NULL DEFAULT NULL COMMENT '上级部门ID；一级部门为NULL',
  `level`         TINYINT      NOT NULL DEFAULT 1 COMMENT '层级：1一级 2二级',
  `manager_name`  VARCHAR(30)  NOT NULL COMMENT '部门负责人（虚构）',
  `is_active`     TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '是否启用',
  `created_at`    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`department_id`),
  UNIQUE KEY `uk_departments_code` (`dept_code`),
  KEY `idx_departments_parent` (`parent_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='部门表（两级，自关联）';

CREATE TABLE `employees` (
  `employee_id` INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '员工ID',
  `emp_no`      VARCHAR(12)  NOT NULL COMMENT '工号',
  `emp_name`    VARCHAR(30)  NOT NULL COMMENT '姓名（虚构）',
  `department_id` INT UNSIGNED NOT NULL COMMENT '所属部门ID',
  `role`        VARCHAR(10)  NOT NULL COMMENT '岗位角色：制单人/审核人/记账人',
  `status`      VARCHAR(10)  NOT NULL COMMENT '在职状态：在职/离职',
  `hire_date`   DATE         NOT NULL COMMENT '入职日期',
  PRIMARY KEY (`employee_id`),
  UNIQUE KEY `uk_employees_no` (`emp_no`),
  KEY `idx_employees_dept` (`department_id`),
  KEY `idx_employees_role` (`role`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='员工表（凭证经办人）';

CREATE TABLE `currencies` (
  `currency_id` INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '币种ID',
  `currency_code` VARCHAR(6) NOT NULL COMMENT '币种代码：CNY/USD/EUR/HKD/JPY',
  `currency_name` VARCHAR(20) NOT NULL COMMENT '币种名称',
  `exchange_rate` DECIMAL(10,4) NOT NULL COMMENT '对人民币汇率；1外币=汇率元',
  `is_base`     TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否本位币：1是 0否',
  PRIMARY KEY (`currency_id`),
  UNIQUE KEY `uk_currencies_code` (`currency_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='币种表';

CREATE TABLE `voucher_types` (
  `voucher_type_id` INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '凭证类型ID',
  `type_code`   VARCHAR(6)   NOT NULL COMMENT '类型代码：SK/FK/ZS',
  `type_name`   VARCHAR(20)  NOT NULL COMMENT '类型名称：收款凭证/付款凭证/转账凭证',
  `prefix`      VARCHAR(4)   NOT NULL COMMENT '凭证号前缀：收/付/转',
  PRIMARY KEY (`voucher_type_id`),
  UNIQUE KEY `uk_voucher_types_code` (`type_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='凭证类型表';

CREATE TABLE `vouchers` (
  `voucher_id`  INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '凭证ID',
  `voucher_no`  VARCHAR(24)  NOT NULL COMMENT '凭证号，如 收-202401-0001',
  `period_id`   INT UNSIGNED NOT NULL COMMENT '所属会计期间ID；凭证日期必落在该期间内',
  `voucher_type_id` INT UNSIGNED NOT NULL COMMENT '凭证类型ID',
  `voucher_date` DATE        NOT NULL COMMENT '制单日期',
  `summary`     VARCHAR(200) NOT NULL COMMENT '凭证摘要',
  `maker_id`    INT UNSIGNED NOT NULL COMMENT '制单人ID',
  `reviewer_id` INT UNSIGNED NULL DEFAULT NULL COMMENT '审核人ID；草稿为NULL',
  `poster_id`   INT UNSIGNED NULL DEFAULT NULL COMMENT '记账人ID；仅已记账凭证有值',
  `status`      VARCHAR(10)  NOT NULL COMMENT '凭证状态：草稿/已审核/已记账/已作废（互斥单值）',
  `total_amount` DECIMAL(14,2) NOT NULL COMMENT '凭证金额（元）；= SUM(分录借方)= SUM(分录贷方)',
  `attachment_count` TINYINT  NOT NULL DEFAULT 0 COMMENT '附件张数',
  `source`      VARCHAR(10)  NOT NULL COMMENT '来源：手工录入/期末结转',
  `created_at`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '制单时间',
  PRIMARY KEY (`voucher_id`),
  UNIQUE KEY `uk_vouchers_no` (`voucher_no`),
  KEY `idx_vouchers_period` (`period_id`),
  KEY `idx_vouchers_date` (`voucher_date`),
  KEY `idx_vouchers_status` (`status`),
  KEY `idx_vouchers_type` (`voucher_type_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='记账凭证主表';

CREATE TABLE `voucher_entries` (
  `entry_id`    INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '分录ID',
  `voucher_id`  INT UNSIGNED NOT NULL COMMENT '凭证ID',
  `line_no`     TINYINT      NOT NULL COMMENT '分录行号，同凭证内从1递增',
  `account_id`  INT UNSIGNED NOT NULL COMMENT '科目ID；只允许末级科目',
  `summary`     VARCHAR(200) NOT NULL COMMENT '分录摘要',
  `debit_amount`  DECIMAL(14,2) NOT NULL DEFAULT 0 COMMENT '借方金额（元）；无借方时写0，不用NULL',
  `credit_amount` DECIMAL(14,2) NOT NULL DEFAULT 0 COMMENT '贷方金额（元）；无贷方时写0，不用NULL',
  `department_id` INT UNSIGNED NULL DEFAULT NULL COMMENT '部门辅助核算；仅损益/成本类分录填写',
  `currency_id` INT UNSIGNED NOT NULL COMMENT '币种ID；金额列统一为本位币（人民币）折算后金额',
  `created_at`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`entry_id`),
  KEY `idx_entries_voucher` (`voucher_id`),
  KEY `idx_entries_account` (`account_id`),
  KEY `idx_entries_dept` (`department_id`),
  KEY `idx_entries_amount` (`debit_amount`, `credit_amount`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='记账凭证明细分录表';

CREATE TABLE `ledger_balances` (
  `balance_id`   INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '余额记录ID',
  `period_id`    INT UNSIGNED NOT NULL COMMENT '会计期间ID',
  `account_id`   INT UNSIGNED NOT NULL COMMENT '末级科目ID',
  `opening_debit`  DECIMAL(16,2) NOT NULL DEFAULT 0 COMMENT '期初借方余额（元）',
  `opening_credit` DECIMAL(16,2) NOT NULL DEFAULT 0 COMMENT '期初贷方余额（元）',
  `period_debit`   DECIMAL(16,2) NOT NULL DEFAULT 0 COMMENT '本期借方发生额（元）；= SUM(已记账分录借方)',
  `period_credit`  DECIMAL(16,2) NOT NULL DEFAULT 0 COMMENT '本期贷方发生额（元）；= SUM(已记账分录贷方)',
  `closing_debit`  DECIMAL(16,2) NOT NULL DEFAULT 0 COMMENT '期末借方余额（元）',
  `closing_credit` DECIMAL(16,2) NOT NULL DEFAULT 0 COMMENT '期末贷方余额（元）',
  PRIMARY KEY (`balance_id`),
  UNIQUE KEY `uk_balances_period_account` (`period_id`, `account_id`),
  KEY `idx_balances_account` (`account_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='科目余额表（仅统计已记账凭证，期末借贷单向列示）';

CREATE TABLE `voucher_audit_log` (
  `audit_id`    INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '流水ID',
  `voucher_id`  INT UNSIGNED NOT NULL COMMENT '凭证ID',
  `action`      VARCHAR(10)  NOT NULL COMMENT '操作：审核/记账',
  `operator_id` INT UNSIGNED NOT NULL COMMENT '操作人ID',
  `action_time` DATETIME     NOT NULL COMMENT '操作时间；制单≤审核≤记账',
  `remark`      VARCHAR(100) NOT NULL DEFAULT '' COMMENT '备注',
  PRIMARY KEY (`audit_id`),
  KEY `idx_audit_voucher` (`voucher_id`),
  KEY `idx_audit_time` (`action_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='凭证审核记账流水表';
"""

FOREIGN_KEYS = """
ALTER TABLE `accounts` ADD CONSTRAINT `fk_accounts_parent` FOREIGN KEY (`parent_id`) REFERENCES `accounts` (`account_id`);
ALTER TABLE `departments` ADD CONSTRAINT `fk_departments_parent` FOREIGN KEY (`parent_id`) REFERENCES `departments` (`department_id`);
ALTER TABLE `employees` ADD CONSTRAINT `fk_employees_dept` FOREIGN KEY (`department_id`) REFERENCES `departments` (`department_id`);
ALTER TABLE `vouchers` ADD CONSTRAINT `fk_vouchers_period` FOREIGN KEY (`period_id`) REFERENCES `accounting_periods` (`period_id`);
ALTER TABLE `vouchers` ADD CONSTRAINT `fk_vouchers_type` FOREIGN KEY (`voucher_type_id`) REFERENCES `voucher_types` (`voucher_type_id`);
ALTER TABLE `vouchers` ADD CONSTRAINT `fk_vouchers_maker` FOREIGN KEY (`maker_id`) REFERENCES `employees` (`employee_id`);
ALTER TABLE `vouchers` ADD CONSTRAINT `fk_vouchers_reviewer` FOREIGN KEY (`reviewer_id`) REFERENCES `employees` (`employee_id`);
ALTER TABLE `vouchers` ADD CONSTRAINT `fk_vouchers_poster` FOREIGN KEY (`poster_id`) REFERENCES `employees` (`employee_id`);
ALTER TABLE `voucher_entries` ADD CONSTRAINT `fk_entries_voucher` FOREIGN KEY (`voucher_id`) REFERENCES `vouchers` (`voucher_id`);
ALTER TABLE `voucher_entries` ADD CONSTRAINT `fk_entries_account` FOREIGN KEY (`account_id`) REFERENCES `accounts` (`account_id`);
ALTER TABLE `voucher_entries` ADD CONSTRAINT `fk_entries_dept` FOREIGN KEY (`department_id`) REFERENCES `departments` (`department_id`);
ALTER TABLE `voucher_entries` ADD CONSTRAINT `fk_entries_currency` FOREIGN KEY (`currency_id`) REFERENCES `currencies` (`currency_id`);
ALTER TABLE `ledger_balances` ADD CONSTRAINT `fk_balances_period` FOREIGN KEY (`period_id`) REFERENCES `accounting_periods` (`period_id`);
ALTER TABLE `ledger_balances` ADD CONSTRAINT `fk_balances_account` FOREIGN KEY (`account_id`) REFERENCES `accounts` (`account_id`);
ALTER TABLE `voucher_audit_log` ADD CONSTRAINT `fk_audit_voucher` FOREIGN KEY (`voucher_id`) REFERENCES `vouchers` (`voucher_id`);
ALTER TABLE `voucher_audit_log` ADD CONSTRAINT `fk_audit_operator` FOREIGN KEY (`operator_id`) REFERENCES `employees` (`employee_id`);
SET FOREIGN_KEY_CHECKS = 1;
"""

TABLE_ORDER = [
    "accounting_periods", "accounts", "departments", "employees",
    "currencies", "voucher_types", "vouchers", "voucher_entries",
    "ledger_balances", "voucher_audit_log",
]

TABLE_LABELS = {
    "accounting_periods": "会计期间", "accounts": "会计科目", "departments": "部门",
    "employees": "员工", "currencies": "币种", "voucher_types": "凭证类型",
    "vouchers": "凭证主表", "voucher_entries": "凭证明细分录",
    "ledger_balances": "科目余额", "voucher_audit_log": "审核记账流水",
}


def insert_statements(table: str, rows: list[tuple]) -> list[str]:
    def fmt(value: object) -> str:
        if value is None:
            return "NULL"
        return q(value) if isinstance(value, str) else str(value)

    out = []
    for start in range(0, len(rows), BATCH):
        chunk = rows[start:start + BATCH]
        values = ",\n".join("(" + ", ".join(fmt(v) for v in row) + ")" for row in chunk)
        out.append(f"INSERT INTO `{table}` VALUES\n{values};")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="生成财务总账数据集 SQL")
    parser.add_argument("--db", default="finance_v2", help="目标库名，默认 finance_v2")
    parser.add_argument("--vouchers", type=int, default=5000, help="凭证数，默认 5000")
    parser.add_argument("--out", default=str(Path(__file__).with_name("finance_full.sql")), help="输出路径")
    args = parser.parse_args()

    rnd = random.Random(SEED)
    accounts, leaf_ids = flatten_accounts()
    periods = build_periods()
    departments = build_departments(rnd)
    employees = build_employees(rnd, [row[0] for row in departments])
    vouchers, entries, audits = build_vouchers(
        rnd, periods, accounts, leaf_ids, departments, employees, args.vouchers
    )
    balances = build_balances(periods, leaf_ids, entries, vouchers)

    tables = {
        "accounting_periods": periods, "accounts": accounts, "departments": departments,
        "employees": employees,
        "currencies": [(i, *row) for i, row in enumerate(CURRENCIES, start=1)],
        "voucher_types": [(i, *row) for i, row in enumerate(VOUCHER_TYPES, start=1)],
        "vouchers": vouchers, "voucher_entries": entries,
        "ledger_balances": balances, "voucher_audit_log": audits,
    }

    total = sum(len(rows) for rows in tables.values())
    header = f"""-- ============================================================================
-- 通用公司财务数据集（总账 / 凭证 / 科目）—— 建库建表 + 模拟数据
-- ============================================================================
-- 数据库名   : {args.db}
-- 数据库版本 : MySQL 8.0+ / 9.x（InnoDB / utf8mb4 / utf8mb4_unicode_ci）
-- 数据区间   : 2024-01-01 ~ 2026-11-26（最后一个期间 2026-11 为已开启）
-- 数据总行数 : {total:,} 行 / {len(tables)} 张表
-- 随机种子   : {SEED}（固定种子，结果可复现）
-- 生成命令   : python data/finance/gen_finance_sql.py --db {args.db} --vouchers {args.vouchers}
--
-- 【表清单与行数】
"""
    for name in TABLE_ORDER:
        header += f"--   {name:<20} {TABLE_LABELS[name]:<12} {len(tables[name]):>7,}\n"

    header += """--
-- 【无争议约定（每个字段只有一个确定语义）】
--   1. 单义：accounts.code 是科目编码，vouchers.voucher_no 是凭证号，二者无交叉；
--      vouchers.total_amount = SUM(分录借方) = SUM(分录贷方)；
--      voucher_entries 金额列统一为「本位币人民币」金额，currency_id 仅标识原币币种。
--   2. 可校验（金额链路，可随时对账）：
--        每张凭证 SUM(debit_amount) = SUM(credit_amount) = vouchers.total_amount
--        ledger_balances.period_debit  = SUM(已记账分录.debit_amount)
--        ledger_balances.period_credit = SUM(已记账分录.credit_amount)
--        期末净额 = (期初借 - 期初贷) + (本期借 - 本期贷)，正数记 closing_debit，负数记 closing_credit
--        下一期 opening_* = 上一期 closing_*
--      口径：余额表只统计 status='已记账' 的凭证；草稿/已审核/已作废均不进余额。
--   3. 空值有定义：无借贷时金额写 0 不用 NULL；reviewer_id 为 NULL 仅表示草稿未审核；
--      department_id 为 NULL 表示该分录不需部门辅助核算（非资产/负债类科目）。
--   4. 状态与流水严格对应：
--        草稿   → reviewer_id=NULL, poster_id=NULL, 无审核/记账流水
--        已审核 → 有 reviewer_id, poster_id=NULL, 有审核流水
--        已记账 → 有 reviewer_id + poster_id, 有审核 + 记账流水
--        已作废 → 分录仍保留且借贷平衡，但不计入余额表
--   5. 时间链：voucher_date 落在所属期间 [start_date, end_date] 内；
--      created_at ≤ 审核时间 ≤ 记账时间 ≤ 2026-11-26；无未来时间。
--   6. 结构：分录只允许记末级科目（is_leaf=1）；损益/成本类分录填部门，其余为 NULL；
--      一级科目与二级科目构成自关联，科目类别用中文枚举（资产/负债/所有者权益/成本/损益）。
--   7. 本数据集模拟总账日常核算，**不含期末损益结转凭证**，因此损益类科目期末保留余额。
--
-- 【使用方法】
--   导入：mysql -h127.0.0.1 -P3306 -uroot -p < finance_full.sql
--   重跑：可重复执行（先 DROP TABLE 再重建）；只影响本库，不触碰 business_v2。
--   校验：执行同目录 verify_finance.sql，全部检查项应为 0
--   评测：questions_finance_v1.json 为配套 NL2SQL 题集，金标准 SQL 实测可执行
--
-- 【免责声明】员工姓名、部门负责人均为程序合成的虚构姓名，不含真实个人信息。
-- ============================================================================

"""

    body = DDL.format(db=args.db) + "\n"
    for name in TABLE_ORDER:
        body += f"\n-- ---- {TABLE_LABELS[name]} {name} ----\n"
        body += "\n".join(insert_statements(name, tables[name])) + "\n"
    body += "\n-- ---- 最后统一加外键（先数据后约束，导入更快）----\n" + FOREIGN_KEYS

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + body, encoding="utf-8")
    print(f"已生成 {out_path} | {total:,} 行 / {len(tables)} 表 | 库名 {args.db}")
    for name in TABLE_ORDER:
        print(f"  {name:<20} {len(tables[name]):>7,}")


if __name__ == "__main__":
    main()
