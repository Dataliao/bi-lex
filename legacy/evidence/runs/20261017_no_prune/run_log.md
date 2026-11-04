# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-17 15:43:29
- 题目总数：9
- 整体准确率：**33.33%**

## ✅ B02 · 每个二级商品分类涉及多少个订单（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=三表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：13.051s（召回 0.005s / 生成 13.003s / 执行 0.043s）｜**token**：输入 1351 + 输出 644 = 1995（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(DISTINCT o.order_id) AS 订单数 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN orders o ON o.order_id = i.order_id GROUP BY c.name
```
预期结果（41 行）：`[["个护健康", 164], ["休闲零食", 700], ["健身器材", 70], ["儿童读物", 177], ["厨具餐具", 198], ["厨房电器", 118], ["啤酒洋酒", 119], ["大家电", 45], ["女装", 378], ["奶粉辅食", 122], ["家具", 17], ["家纺", 171], ["家装建材", 41], ["小说文学", 218], ["彩妆香水", 281], ["影音娱乐", 116], ["户外装备", 66], ["手机通讯", 111], ["教辅考试", 155], ["数码配件", 270], ["文娱乐器", 64], ["智能穿戴", 95], ["洗护清洁", 429], ["玩具乐器", 124], ["球类运动", 122], ["生活电器", 116], ["生鲜果蔬", 224], ["电脑办公",`

**模型生成 SQL**
```sql
SELECT c.name AS category_name, COUNT(DISTINCT oi.order_id) AS order_count FROM order_items oi JOIN categories c ON oi.category_id = c.category_id WHERE c.level = 2 GROUP BY c.category_id, c.name ORDER BY order_count DESC LIMIT 100
```
实际结果：41 行：`[["休闲零食", 700], ["纸品湿巾", 489], ["洗护清洁", 429], ["女装", 378], ["面部护理", 313], ["粮油调味", 299], ["彩妆香水", 281], ["酒水饮料", 278], ["数码配件", 270], ["生鲜果蔬", 224], ["鞋靴", 223], ["小说文学", 218], ["饮料冲调", 208], ["男装", 201], ["厨具餐具", 198], ["童装童鞋", 195], ["儿童读物", 177], ["家纺", 171], ["个护健康", 164], ["运动服饰", 159], ["教辅考试", 155], ["玩具乐器", 124], ["奶粉辅食", 122], ["球类运动", 122], ["纸尿裤", 120], ["葡萄酒", 119], ["啤酒洋酒", 119], ["厨房`

---

## ❌ B03 · 各会员等级客户的购买件数分别是多少？请按件数降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', 4313.0)，实际 (1.0, 5820.0)
- **耗时**：25.84s（召回 0.002s / 生成 25.79s / 执行 0.048s）｜**token**：输入 1334 + 输出 1130 = 2464（1 次调用）
- **召回**：1 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, SUM(i.quantity) AS 购买件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 购买件数 DESC
```
预期结果（4 行）：`[["青铜会员", "5820"], ["白银会员", "4313"], ["黄金会员", "1269"], ["铂金会员", "298"]]`

**模型生成 SQL**
```sql
SELECT
  c.member_level AS member_level,
  COALESCE(SUM(oi.quantity), 0) AS purchase_qty
FROM customers c
LEFT JOIN orders o ON c.customer_id = o.customer_id
LEFT JOIN order_items oi ON o.order_id = oi.order_id
GROUP BY c.member_level
ORDER BY purchase_qty DESC
LIMIT 100
```
实际结果：4 行：`[[1, 5820.0], [2, 4313.0], [3, 1269.0], [4, 298.0]]`

---

## ✅ B04 · 各销售渠道下每个二级分类的销售额分别是多少？请按渠道和销售额排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果正确 —— 结果集一致（246 行）
- **耗时**：25.731s（召回 0.006s / 生成 25.684s / 执行 0.041s）｜**token**：输入 1376 + 输出 926 = 2302（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, c.name AS 二级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN categories c ON c.category_id = i.category_id GROUP BY o.channel, c.name ORDER BY o.channel, 销售额 DESC
```
预期结果（246 行）：`[["京东", "手机通讯", "145720.67"], ["京东", "电脑办公", "75679.89"], ["京东", "大家电", "35941.90"], ["京东", "厨房电器", "27669.24"], ["京东", "女装", "23135.02"], ["京东", "面部护理", "18195.79"], ["京东", "休闲零食", "16798.12"], ["京东", "生活电器", "15776.94"], ["京东", "影音娱乐", "14322.99"], ["京东", "智能穿戴", "13448.35"], ["京东", "家纺", "12853.69"], ["京东", "鞋靴", "11377.39"], ["京东", "奶粉辅食", "10590.43"], ["京东", "男装", "9730.57"], ["京东", "酒水饮料", "`

**模型生成 SQL**
```sql
SELECT o.channel AS channel, c.name AS category_name, SUM(oi.subtotal) AS total_sales
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY o.channel, c.name
ORDER BY o.channel, total_sales DESC
LIMIT 1000
```
实际结果：246 行：`[["京东", "手机通讯", 145720.67], ["京东", "电脑办公", 75679.89], ["京东", "大家电", 35941.9], ["京东", "厨房电器", 27669.24], ["京东", "女装", 23135.02], ["京东", "面部护理", 18195.79], ["京东", "休闲零食", 16798.12], ["京东", "生活电器", 15776.94], ["京东", "影音娱乐", 14322.99], ["京东", "智能穿戴", 13448.35], ["京东", "家纺", 12853.69], ["京东", "鞋靴", 11377.39], ["京东", "奶粉辅食", 10590.43], ["京东", "男装", 9730.57], ["京东", "酒水饮料", 8875.47], ["京东", "运动服饰", 8292.`

---

## ✅ B05 · 每个区域各二级分类的购买件数分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（286 行）
- **耗时**：29.403s（召回 0.001s / 生成 29.362s / 执行 0.04s）｜**token**：输入 1403 + 输出 1372 = 2775（1 次调用）
- **召回**：3 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, cat.name AS 二级分类, SUM(i.quantity) AS 件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN categories cat ON cat.category_id = i.category_id GROUP BY c.region, cat.name
```
预期结果（286 行）：`[["华中", "教辅考试", "42"], ["华中", "彩妆香水", "67"], ["华中", "电脑办公", "11"], ["华中", "葡萄酒", "43"], ["华中", "女装", "92"], ["华中", "洗护清洁", "103"], ["华中", "休闲零食", "126"], ["华中", "男装", "35"], ["华中", "面部护理", "72"], ["华中", "健身器材", "31"], ["华中", "智能穿戴", "14"], ["华中", "运动服饰", "43"], ["华中", "奶粉辅食", "19"], ["华中", "小说文学", "53"], ["华中", "鞋靴", "53"], ["华中", "酒水饮料", "72"], ["华中", "数码配件", "66"], ["华中", "白酒", "27"], ["华中", "纸品`

**模型生成 SQL**
```sql
SELECT o.region AS 区域, c.name AS 二级分类, SUM(oi.quantity) AS 购买件数
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY o.region, c.name
ORDER BY o.region, c.name, SUM(oi.quantity) DESC
LIMIT 1000
```
实际结果：286 行：`[["东北", "个护健康", 32.0], ["东北", "休闲零食", 115.0], ["东北", "健身器材", 14.0], ["东北", "儿童读物", 16.0], ["东北", "厨具餐具", 40.0], ["东北", "厨房电器", 16.0], ["东北", "啤酒洋酒", 18.0], ["东北", "大家电", 6.0], ["东北", "女装", 39.0], ["东北", "奶粉辅食", 14.0], ["东北", "家具", 2.0], ["东北", "家纺", 22.0], ["东北", "家装建材", 5.0], ["东北", "小说文学", 40.0], ["东北", "彩妆香水", 47.0], ["东北", "影音娱乐", 22.0], ["东北", "户外装备", 9.0], ["东北", "手机通讯", 18.0], ["东北", "教辅考试"`

---

## ❌ B06 · 各会员等级客户购买的商品一共涉及多少个不同品牌（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=四表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', 50.0)，实际 (1.0, 50.0)
- **耗时**：18.69s（召回 0.001s / 生成 18.637s / 执行 0.052s）｜**token**：输入 1334 + 输出 885 = 2219（1 次调用）
- **召回**：1 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 品牌数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = i.product_id GROUP BY c.member_level_name
```
预期结果（4 行）：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

**模型生成 SQL**
```sql
SELECT c.member_level AS member_level, COUNT(DISTINCT p.brand_id) AS brand_count FROM customers c JOIN orders o ON c.customer_id = o.customer_id JOIN order_items oi ON o.order_id = oi.order_id JOIN products p ON oi.product_id = p.product_id GROUP BY c.member_level ORDER BY c.member_level LIMIT 100
```
实际结果：4 行：`[[1, 50], [2, 50], [3, 50], [4, 46]]`

---

## ❌ B08 · 各渠道下每个品牌的商品销售额分别是多少元？请按销售额降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果不符 —— 行数不同：预期 299 行，实际 100 行
- **耗时**：24.621s（召回 0.002s / 生成 24.582s / 执行 0.037s）｜**token**：输入 1376 + 输出 1141 = 2517（1 次调用）
- **召回**：2 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, b.name AS 品牌, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN products p ON p.product_id = i.product_id JOIN brands b ON b.brand_id = p.brand_id GROUP BY o.channel, b.name ORDER BY 销售额 DESC
```
预期结果（299 行）：`[["京东", "星辰", "119340.26"], ["天猫", "启元", "84913.30"], ["线下门店", "格物", "71330.13"], ["抖音商城", "启元", "61049.56"], ["线下门店", "启元", "60142.22"], ["天猫", "格物", "56679.58"], ["线下门店", "云川", "54177.37"], ["京东", "清风", "53498.43"], ["天猫", "云川", "49267.95"], ["京东", "格物", "45029.99"], ["京东", "睿科", "44556.88"], ["天猫", "星辰", "41624.69"], ["微信小程序", "启元", "40410.79"], ["线下门店", "清风", "38514.58"], ["天猫", "清风", "36283.6`

**模型生成 SQL**
```sql
SELECT o.channel AS channel, b.name AS brand_name, SUM(oi.subtotal) AS sales_amount FROM order_items oi JOIN orders o ON oi.order_id = o.order_id JOIN products p ON oi.product_id = p.product_id JOIN brands b ON p.brand_id = b.brand_id GROUP BY o.channel, b.name ORDER BY sales_amount DESC LIMIT 100
```
实际结果：100 行：`[["京东", "星辰", 119340.26], ["天猫", "启元", 84913.3], ["线下门店", "格物", 71330.13], ["抖音商城", "启元", 61049.56], ["线下门店", "启元", 60142.22], ["天猫", "格物", 56679.58], ["线下门店", "云川", 54177.37], ["京东", "清风", 53498.43], ["天猫", "云川", 49267.95], ["京东", "格物", 45029.99], ["京东", "睿科", 44556.88], ["天猫", "星辰", 41624.69], ["微信小程序", "启元", 40410.79], ["线下门店", "清风", 38514.58], ["天猫", "清风", 36283.65], ["微信小程序", "睿科", 30936.18],`

---

## ❌ C05 · 每个会员等级在各区域分别有多少位客户？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', '东北', 11.0)，实际 (1.0, '东北', 79.0)
- **耗时**：10.545s（召回 0.002s / 生成 10.539s / 执行 0.004s）｜**token**：输入 1426 + 输出 510 = 1936（1 次调用）
- **召回**：4 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(*) AS 客户数 FROM customers GROUP BY member_level_name, region
```
预期结果（21 行）：`[["铂金会员", "华中", 1], ["白银会员", "西北", 7], ["黄金会员", "华东", 5], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["黄金会员", "华南", 3], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["黄金会员", "华中", 1], ["青铜会员", "华北", 166], ["青铜会员", "华东", 266], ["白银会员", "东北", 11], ["青铜会员", "华南", 185], ["青铜会员", "华中", 91], ["白银会员", "西南", 5], ["青铜会员", "西南", 68], ["青铜会员", "东北", 79], ["黄金会员", "华北", 2], ["黄金会员", "东北", 2], ["青铜会员", "西北", 30], ["铂金`

**模型生成 SQL**
```sql
SELECT member_level, region, COUNT(*) AS customer_count FROM customers GROUP BY member_level, region ORDER BY member_level, region LIMIT 1000
```
实际结果：21 行：`[[1, "东北", 79], [1, "华东", 266], [1, "华中", 91], [1, "华北", 166], [1, "华南", 185], [1, "西北", 30], [1, "西南", 68], [2, "东北", 11], [2, "华东", 32], [2, "华中", 12], [2, "华北", 16], [2, "华南", 17], [2, "西北", 7], [2, "西南", 5], [3, "东北", 2], [3, "华东", 5], [3, "华中", 1], [3, "华北", 2], [3, "华南", 3], [4, "华东", 1], [4, "华中", 1]]`

---

## ❌ E06 · 各会员等级客户的人均订单数是多少？请按人均订单数降序排列，保留两位小数。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', 17.54)，实际 (1.0, '青铜会员', 2.96)
- **耗时**：28.589s（召回 0.001s / 生成 28.581s / 执行 0.007s）｜**token**：输入 1385 + 输出 1438 = 2823（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, ROUND(COUNT(*) / COUNT(DISTINCT c.customer_id), 2) AS 人均订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 人均订单数 DESC
```
预期结果（4 行）：`[["铂金会员", "57.50"], ["黄金会员", "39.38"], ["白银会员", "17.54"], ["青铜会员", "4.20"]]`

**模型生成 SQL**
```sql
SELECT c.member_level AS member_level, c.member_level_name AS member_level_name, ROUND(SUM(COALESCE(c.total_orders, 0)) / COUNT(c.customer_id), 2) AS avg_orders_per_customer FROM customers c GROUP BY c.member_level, c.member_level_name ORDER BY avg_orders_per_customer DESC LIMIT 100
```
实际结果：4 行：`[[4, "铂金会员", 57.5], [3, "黄金会员", 39.38], [2, "白银会员", 17.54], [1, "青铜会员", 2.96]]`

---

## ❌ E07 · 各一级商品分类的销售额，分别占全站销售额的百分之多少？请用百分数表示并保留两位小数，按占比降序排列。

- **维度**：query_type=占比计算 / aggregation=SUM / join=自关联 / filter=标量子查询 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行数不同：预期 10 行，实际 0 行
- **耗时**：243.152s（召回 0.001s / 生成 243.143s / 执行 0.008s）｜**token**：输入 1338 + 输出 3057 = 4395（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal) * 100.0 / (SELECT SUM(subtotal) FROM order_items), 2) AS 占比 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 占比 DESC
```
预期结果（10 行）：`[["数码", "45.04"], ["家电", "14.05"], ["服饰", "9.21"], ["美妆", "7.12"], ["食品", "6.72"], ["母婴", "5.24"], ["酒水", "3.69"], ["家居", "3.68"], ["运动", "3.37"], ["图书", "1.90"]]`

**模型生成 SQL**
```sql
SELECT c.name AS 一级分类,
       CONCAT(COALESCE(ROUND(SUM(oi.subtotal) * 100.0 / NULLIF((SELECT SUM(subtotal) FROM order_items), 0), 2), 0), '%') AS 占比
FROM order_items oi
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 1
GROUP BY c.category_id, c.name
ORDER BY SUM(oi.subtotal) DESC
LIMIT 100
```
实际结果：0 行：`[]`

---
