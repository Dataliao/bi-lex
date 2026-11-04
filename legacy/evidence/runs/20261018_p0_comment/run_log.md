# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-18 13:35:04
- 题目总数：5
- 整体准确率：**20.0%**

## ❌ B03 · 各会员等级客户的购买件数分别是多少？请按件数降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', 4313.0)，实际 (1.0, 5820.0)
- **耗时**：118.47s（召回 0.004s / 生成 118.413s / 执行 0.053s）｜**token**：输入 2332 + 输出 5156 = 7488（1 次调用）
- **召回**：1 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, SUM(i.quantity) AS 购买件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 购买件数 DESC
```
预期结果（4 行）：`[["青铜会员", "5820"], ["白银会员", "4313"], ["黄金会员", "1269"], ["铂金会员", "298"]]`

**模型生成 SQL**
```sql
SELECT c.member_level AS 会员等级, COALESCE(SUM(oi.quantity), 0) AS 购买件数
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
GROUP BY c.member_level
ORDER BY 购买件数 DESC
LIMIT 100
```
实际结果：4 行：`[[1, 5820.0], [2, 4313.0], [3, 1269.0], [4, 298.0]]`

---

## ❌ B06 · 各会员等级客户购买的商品一共涉及多少个不同品牌（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=四表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', 50.0)，实际 (1.0, 50.0)
- **耗时**：68.945s（召回 0.002s / 生成 68.896s / 执行 0.046s）｜**token**：输入 2332 + 输出 2414 = 4746（1 次调用）
- **召回**：1 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 品牌数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = i.product_id GROUP BY c.member_level_name
```
预期结果（4 行）：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

**模型生成 SQL**
```sql
SELECT c.member_level AS 会员等级, COUNT(DISTINCT b.brand_id) AS 不同品牌数 FROM customers c JOIN orders o ON c.customer_id = o.customer_id JOIN order_items oi ON o.order_id = oi.order_id JOIN products p ON oi.product_id = p.product_id JOIN brands b ON p.brand_id = b.brand_id GROUP BY c.member_level ORDER BY c.member_level LIMIT 100
```
实际结果：4 行：`[[1, 50], [2, 50], [3, 50], [4, 46]]`

---

## ✅ C05 · 每个会员等级在各区域分别有多少位客户？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（21 行）
- **耗时**：21.15s（召回 0.002s / 生成 21.141s / 执行 0.007s）｜**token**：输入 2424 + 输出 563 = 2987（1 次调用）
- **召回**：4 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(*) AS 客户数 FROM customers GROUP BY member_level_name, region
```
预期结果（21 行）：`[["铂金会员", "华中", 1], ["白银会员", "西北", 7], ["黄金会员", "华东", 5], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["黄金会员", "华南", 3], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["黄金会员", "华中", 1], ["青铜会员", "华北", 166], ["青铜会员", "华东", 266], ["白银会员", "东北", 11], ["青铜会员", "华南", 185], ["青铜会员", "华中", 91], ["白银会员", "西南", 5], ["青铜会员", "西南", 68], ["青铜会员", "东北", 79], ["黄金会员", "华北", 2], ["黄金会员", "东北", 2], ["青铜会员", "西北", 30], ["铂金`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(*) AS 客户数 FROM customers GROUP BY member_level, member_level_name, region ORDER BY member_level, region LIMIT 100
```
实际结果：21 行：`[["青铜会员", "东北", 79], ["青铜会员", "华东", 266], ["青铜会员", "华中", 91], ["青铜会员", "华北", 166], ["青铜会员", "华南", 185], ["青铜会员", "西北", 30], ["青铜会员", "西南", 68], ["白银会员", "东北", 11], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["白银会员", "西北", 7], ["白银会员", "西南", 5], ["黄金会员", "东北", 2], ["黄金会员", "华东", 5], ["黄金会员", "华中", 1], ["黄金会员", "华北", 2], ["黄金会员", "华南", 3], ["铂金会员", "华东", 1], ["铂金`

---

## ❌ E06 · 各会员等级客户的人均订单数是多少？请按人均订单数降序排列，保留两位小数。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('青铜会员', 4.2)，实际 ('青铜会员', 2.96)
- **耗时**：19.141s（召回 0.005s / 生成 19.129s / 执行 0.007s）｜**token**：输入 2383 + 输出 766 = 3149（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, ROUND(COUNT(*) / COUNT(DISTINCT c.customer_id), 2) AS 人均订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 人均订单数 DESC
```
预期结果（4 行）：`[["铂金会员", "57.50"], ["黄金会员", "39.38"], ["白银会员", "17.54"], ["青铜会员", "4.20"]]`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, ROUND(COALESCE(SUM(total_orders), 0) / COUNT(*), 2) AS 人均订单数 FROM customers GROUP BY member_level, member_level_name ORDER BY 人均订单数 DESC LIMIT 100
```
实际结果：4 行：`[["铂金会员", 57.5], ["黄金会员", 39.38], ["白银会员", 17.54], ["青铜会员", 2.96]]`

---

## 💥 E07 · 各一级商品分类的销售额，分别占全站销售额的百分之多少？请用百分数表示并保留两位小数，按占比降序排列。

- **维度**：query_type=占比计算 / aggregation=SUM / join=自关联 / filter=标量子查询 / time=无 / group_order=分组+排序
- **判定**：执行失败 —— SQL 执行错误：(1055, "Expression #3 of SELECT list is not in GROUP BY clause and contains nonaggregated column 't.total_sales' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")
- **耗时**：65.873s（召回 0.002s / 生成 65.848s / 执行 0.023s）｜**token**：输入 2336 + 输出 3027 = 5363（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal) * 100.0 / (SELECT SUM(subtotal) FROM order_items), 2) AS 占比 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 占比 DESC
```
预期结果（10 行）：`[["数码", "45.04"], ["家电", "14.05"], ["服饰", "9.21"], ["美妆", "7.12"], ["食品", "6.72"], ["母婴", "5.24"], ["酒水", "3.69"], ["家居", "3.68"], ["运动", "3.37"], ["图书", "1.90"]]`

**模型生成 SQL**
```sql
SELECT
  c1.name AS category_name,
  ROUND(SUM(oi.subtotal), 2) AS sales_amount,
  ROUND(SUM(oi.subtotal) * 100.0 / NULLIF(t.total_sales, 0), 2) AS sales_percentage
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN categories c ON oi.category_id = c.category_id
JOIN categories c1 ON c1.category_id = COALESCE(c.parent_id, c.category_id)
CROSS JOIN (
  SELECT SUM(oi2.subtotal) AS total_sales
  FROM order_items oi2
  JOIN orders o2 ON oi2.order_id = o2.order_id
  WHERE o2.order_status IN ('已付款', '已发货', '已完成')
) t
WHERE o.order_status IN ('已付款', '已发货', '已完成')
GROUP BY c1.category_id, c1.name
ORDER BY sales_percentage DESC
LIMIT 100
```
实际结果：0 行：`[]`
执行错误：`SQL 执行错误：(1055, "Expression #3 of SELECT list is not in GROUP BY clause and contains nonaggregated column 't.total_sales' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")`

---
