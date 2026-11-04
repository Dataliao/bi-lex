# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-18 19:13:33
- 题目总数：1
- 整体准确率：**100.0%**

## ✅ E07 · 各一级商品分类的销售额，分别占全站销售额的百分之多少？请用百分数表示并保留两位小数，按占比降序排列。

- **维度**：query_type=占比计算 / aggregation=SUM / join=自关联 / filter=标量子查询 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（10 行）
- **耗时**：101.707s（召回 0.001s / 生成 101.653s / 执行 0.053s）｜**token**：输入 1738 + 输出 3872 = 5610（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal) * 100.0 / (SELECT SUM(subtotal) FROM order_items), 2) AS 占比 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 占比 DESC
```
预期结果（10 行）：`[["数码", "45.04"], ["家电", "14.05"], ["服饰", "9.21"], ["美妆", "7.12"], ["食品", "6.72"], ["母婴", "5.24"], ["酒水", "3.69"], ["家居", "3.68"], ["运动", "3.37"], ["图书", "1.90"]]`

**模型生成 SQL**
```sql
SELECT c1.name AS 一级商品分类,
       CONCAT(FORMAT(COALESCE(COALESCE(SUM(oi.subtotal), 0) * 100 / NULLIF((SELECT COALESCE(SUM(oi2.subtotal), 0) FROM order_items oi2), 0), 0), 2), '%') AS 销售额占比
FROM categories c1
LEFT JOIN categories c2 ON c2.parent_id = c1.category_id
LEFT JOIN order_items oi ON oi.category_id = c2.category_id
WHERE c1.level = 1
GROUP BY c1.category_id, c1.name
ORDER BY COALESCE(SUM(oi.subtotal), 0) DESC
LIMIT 500
```
实际结果：10 行：`[["数码", "45.04%"], ["家电", "14.05%"], ["服饰", "9.21%"], ["美妆", "7.12%"], ["食品", "6.72%"], ["母婴", "5.24%"], ["酒水", "3.69%"], ["家居", "3.68%"], ["运动", "3.37%"], ["图书", "1.90%"]]`

---
