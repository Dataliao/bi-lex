# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-18 17:46:17
- 题目总数：12
- 整体准确率：**83.33%**

## ✅ B01 · 每个区域的商品销售额分别是多少元？请按销售额从高到低排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（7 行）
- **耗时**：17.787s（召回 0.002s / 生成 17.737s / 执行 0.047s）｜**token**：输入 1715 + 输出 818 = 2533（1 次调用）
- **召回**：3 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.region ORDER BY 销售额 DESC
```
预期结果（7 行）：`[["华东", "785168.16"], ["华南", "442742.81"], ["华北", "358973.72"], ["华中", "319695.14"], ["东北", "221234.36"], ["西南", "133594.24"], ["西北", "68289.74"]]`

**模型生成 SQL**
```sql
SELECT o.region AS 销售区域, SUM(oi.subtotal) AS 商品销售额 FROM orders o JOIN order_items oi ON o.order_id = oi.order_id GROUP BY o.region ORDER BY 商品销售额 DESC LIMIT 500
```
实际结果：7 行：`[["华东", 785168.16], ["华南", 442742.81], ["华北", 358973.72], ["华中", 319695.14], ["东北", 221234.36], ["西南", 133594.24], ["西北", 68289.74]]`

---

## ✅ B02 · 每个二级商品分类涉及多少个订单（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=三表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：23.124s（召回 0.001s / 生成 23.107s / 执行 0.016s）｜**token**：输入 1661 + 输出 1154 = 2815（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(DISTINCT o.order_id) AS 订单数 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN orders o ON o.order_id = i.order_id GROUP BY c.name
```
预期结果（41 行）：`[["个护健康", 164], ["休闲零食", 700], ["健身器材", 70], ["儿童读物", 177], ["厨具餐具", 198], ["厨房电器", 118], ["啤酒洋酒", 119], ["大家电", 45], ["女装", 378], ["奶粉辅食", 122], ["家具", 17], ["家纺", 171], ["家装建材", 41], ["小说文学", 218], ["彩妆香水", 281], ["影音娱乐", 116], ["户外装备", 66], ["手机通讯", 111], ["教辅考试", 155], ["数码配件", 270], ["文娱乐器", 64], ["智能穿戴", 95], ["洗护清洁", 429], ["玩具乐器", 124], ["球类运动", 122], ["生活电器", 116], ["生鲜果蔬", 224], ["电脑办公",`

**模型生成 SQL**
```sql
SELECT c.name AS 二级商品分类, COUNT(DISTINCT oi.order_id) AS 订单数 FROM order_items oi JOIN categories c ON oi.category_id = c.category_id WHERE c.level = 2 GROUP BY c.category_id, c.name LIMIT 500
```
实际结果：41 行：`[["大家电", 45], ["厨房电器", 118], ["生活电器", 116], ["个护健康", 164], ["手机通讯", 111], ["电脑办公", 62], ["影音娱乐", 116], ["智能穿戴", 95], ["数码配件", 270], ["休闲零食", 700], ["粮油调味", 299], ["生鲜果蔬", 224], ["酒水饮料", 278], ["女装", 378], ["男装", 201], ["鞋靴", 223], ["箱包", 80], ["面部护理", 313], ["彩妆香水", 281], ["洗护清洁", 429], ["纸品湿巾", 489], ["奶粉辅食", 122], ["纸尿裤", 120], ["玩具乐器", 124], ["童装童鞋", 195], ["运动服饰", 159], ["健身器材", 70], ["户外装备", `

---

## ✅ B03 · 各会员等级客户的购买件数分别是多少？请按件数降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：19.439s（召回 0.001s / 生成 19.399s / 执行 0.039s）｜**token**：输入 1644 + 输出 773 = 2417（1 次调用）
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
  c.member_level_name AS 会员等级,
  SUM(oi.quantity) AS 购买件数
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
GROUP BY c.member_level_name
ORDER BY 购买件数 DESC
LIMIT 500
```
实际结果：4 行：`[["青铜会员", 5820.0], ["白银会员", 4313.0], ["黄金会员", 1269.0], ["铂金会员", 298.0]]`

---

## ✅ B04 · 各销售渠道下每个二级分类的销售额分别是多少？请按渠道和销售额排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果正确 —— 结果集一致（246 行）
- **耗时**：28.355s（召回 0.001s / 生成 28.318s / 执行 0.035s）｜**token**：输入 1686 + 输出 1426 = 3112（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, c.name AS 二级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN categories c ON c.category_id = i.category_id GROUP BY o.channel, c.name ORDER BY o.channel, 销售额 DESC
```
预期结果（246 行）：`[["京东", "手机通讯", "145720.67"], ["京东", "电脑办公", "75679.89"], ["京东", "大家电", "35941.90"], ["京东", "厨房电器", "27669.24"], ["京东", "女装", "23135.02"], ["京东", "面部护理", "18195.79"], ["京东", "休闲零食", "16798.12"], ["京东", "生活电器", "15776.94"], ["京东", "影音娱乐", "14322.99"], ["京东", "智能穿戴", "13448.35"], ["京东", "家纺", "12853.69"], ["京东", "鞋靴", "11377.39"], ["京东", "奶粉辅食", "10590.43"], ["京东", "男装", "9730.57"], ["京东", "酒水饮料", "`

**模型生成 SQL**
```sql
SELECT
  o.channel AS channel,
  c.name AS category_name,
  SUM(oi.subtotal) AS sales_amount
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY o.channel, c.name
ORDER BY channel, sales_amount DESC
LIMIT 500
```
实际结果：246 行：`[["京东", "手机通讯", 145720.67], ["京东", "电脑办公", 75679.89], ["京东", "大家电", 35941.9], ["京东", "厨房电器", 27669.24], ["京东", "女装", 23135.02], ["京东", "面部护理", 18195.79], ["京东", "休闲零食", 16798.12], ["京东", "生活电器", 15776.94], ["京东", "影音娱乐", 14322.99], ["京东", "智能穿戴", 13448.35], ["京东", "家纺", 12853.69], ["京东", "鞋靴", 11377.39], ["京东", "奶粉辅食", 10590.43], ["京东", "男装", 9730.57], ["京东", "酒水饮料", 8875.47], ["京东", "运动服饰", 8292.`

---

## ✅ B05 · 每个区域各二级分类的购买件数分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（286 行）
- **耗时**：19.099s（召回 0.001s / 生成 19.062s / 执行 0.036s）｜**token**：输入 1713 + 输出 1065 = 2778（1 次调用）
- **召回**：3 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, cat.name AS 二级分类, SUM(i.quantity) AS 件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN categories cat ON cat.category_id = i.category_id GROUP BY c.region, cat.name
```
预期结果（286 行）：`[["华中", "教辅考试", "42"], ["华中", "彩妆香水", "67"], ["华中", "电脑办公", "11"], ["华中", "葡萄酒", "43"], ["华中", "女装", "92"], ["华中", "洗护清洁", "103"], ["华中", "休闲零食", "126"], ["华中", "男装", "35"], ["华中", "面部护理", "72"], ["华中", "健身器材", "31"], ["华中", "智能穿戴", "14"], ["华中", "运动服饰", "43"], ["华中", "奶粉辅食", "19"], ["华中", "小说文学", "53"], ["华中", "鞋靴", "53"], ["华中", "酒水饮料", "72"], ["华中", "数码配件", "66"], ["华中", "白酒", "27"], ["华中", "纸品`

**模型生成 SQL**
```sql
SELECT
  o.region AS 区域,
  c.name AS 二级分类,
  COALESCE(SUM(oi.quantity), 0) AS 购买件数
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY o.region, c.name
LIMIT 500
```
实际结果：286 行：`[["华中", "大家电", 8.0], ["华北", "大家电", 5.0], ["东北", "大家电", 6.0], ["华东", "大家电", 20.0], ["华南", "大家电", 30.0], ["西南", "大家电", 3.0], ["西北", "大家电", 2.0], ["华东", "厨房电器", 59.0], ["西南", "厨房电器", 11.0], ["华南", "厨房电器", 28.0], ["华中", "厨房电器", 33.0], ["华北", "厨房电器", 29.0], ["东北", "厨房电器", 16.0], ["西北", "厨房电器", 5.0], ["华北", "生活电器", 43.0], ["华中", "生活电器", 20.0], ["华南", "生活电器", 44.0], ["华东", "生活电器", 52.0], ["西北", "生活电器", 8`

---

## ✅ B06 · 各会员等级客户购买的商品一共涉及多少个不同品牌（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=四表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：19.97s（召回 0.001s / 生成 19.933s / 执行 0.036s）｜**token**：输入 1644 + 输出 978 = 2622（1 次调用）
- **召回**：1 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 品牌数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = i.product_id GROUP BY c.member_level_name
```
预期结果（4 行）：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 不同品牌数 FROM customers c JOIN orders o ON o.customer_id = c.customer_id JOIN order_items oi ON oi.order_id = o.order_id JOIN products p ON p.product_id = oi.product_id GROUP BY c.member_level_name ORDER BY c.member_level_name LIMIT 500
```
实际结果：4 行：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

---

## ✅ B07 · 各个一级商品分类的销售额分别是多少元？请按销售额从高到低排列（分类表是两级的，注意一级与二级的关系）。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=自关联 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（10 行）
- **耗时**：167.907s（召回 0.001s / 生成 167.744s / 执行 0.162s）｜**token**：输入 1647 + 输出 8408 = 10055（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 销售额 DESC
```
预期结果（10 行）：`[["数码", "1049200.00"], ["家电", "327212.50"], ["服饰", "214470.92"], ["美妆", "165838.33"], ["食品", "156556.47"], ["母婴", "121975.30"], ["酒水", "85882.39"], ["家居", "85643.56"], ["运动", "78607.52"], ["图书", "44311.18"]]`

**模型生成 SQL**
```sql
SELECT
  t.name AS top_category_name,
  COALESCE(SUM(s.subtotal), 0) AS sales_amount
FROM categories t
LEFT JOIN (
  SELECT
    COALESCE(p.category_id, c.category_id) AS top_category_id,
    oi.subtotal
  FROM order_items oi
  JOIN categories c ON oi.category_id = c.category_id
  LEFT JOIN categories p ON c.parent_id = p.category_id
) s ON t.category_id = s.top_category_id
WHERE t.level = 1 OR t.parent_id IS NULL OR t.parent_id = 0
GROUP BY t.category_id, t.name
ORDER BY sales_amount DESC
LIMIT 500
```
实际结果：10 行：`[["数码", 1049200.0], ["家电", 327212.5], ["服饰", 214470.92], ["美妆", 165838.33], ["食品", 156556.47], ["母婴", 121975.3], ["酒水", 85882.39], ["家居", 85643.56], ["运动", 78607.52], ["图书", 44311.18]]`

---

## ✅ C05 · 每个会员等级在各区域分别有多少位客户？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（21 行）
- **耗时**：15.391s（召回 0.002s / 生成 15.385s / 执行 0.004s）｜**token**：输入 1736 + 输出 716 = 2452（1 次调用）
- **召回**：4 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(*) AS 客户数 FROM customers GROUP BY member_level_name, region
```
预期结果（21 行）：`[["铂金会员", "华中", 1], ["白银会员", "西北", 7], ["黄金会员", "华东", 5], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["黄金会员", "华南", 3], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["黄金会员", "华中", 1], ["青铜会员", "华北", 166], ["青铜会员", "华东", 266], ["白银会员", "东北", 11], ["青铜会员", "华南", 185], ["青铜会员", "华中", 91], ["白银会员", "西南", 5], ["青铜会员", "西南", 68], ["青铜会员", "东北", 79], ["黄金会员", "华北", 2], ["黄金会员", "东北", 2], ["青铜会员", "西北", 30], ["铂金`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(customer_id) AS 客户数 FROM customers GROUP BY member_level_name, region ORDER BY member_level_name, region LIMIT 500
```
实际结果：21 行：`[["白银会员", "东北", 11], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["白银会员", "西北", 7], ["白银会员", "西南", 5], ["铂金会员", "华东", 1], ["铂金会员", "华中", 1], ["青铜会员", "东北", 79], ["青铜会员", "华东", 266], ["青铜会员", "华中", 91], ["青铜会员", "华北", 166], ["青铜会员", "华南", 185], ["青铜会员", "西北", 30], ["青铜会员", "西南", 68], ["黄金会员", "东北", 2], ["黄金会员", "华东", 5], ["黄金会员", "华中", 1], ["黄金会员", "华北", 2], ["黄金`

---

## ✅ D01 · 销售额最高的 5 个二级商品分类，请给出分类名称和销售额。

- **维度**：query_type=TopN / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（5 行）
- **耗时**：24.66s（召回 0.002s / 生成 24.64s / 执行 0.017s）｜**token**：输入 1795 + 输出 1279 = 3074（1 次调用）
- **召回**：7 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN categories c ON c.category_id = i.category_id GROUP BY c.category_id, c.name ORDER BY 销售额 DESC LIMIT 5
```
预期结果（5 行）：`[["手机通讯", "454525.24"], ["电脑办公", "325461.48"], ["影音娱乐", "206359.24"], ["大家电", "151907.77"], ["厨房电器", "94320.61"]]`

**模型生成 SQL**
```sql
SELECT c.name AS 分类名称, SUM(oi.subtotal) AS 销售额
FROM order_items oi
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY c.name
ORDER BY 销售额 DESC
LIMIT 5
```
实际结果：5 行：`[["手机通讯", 454525.24], ["电脑办公", 325461.48], ["影音娱乐", 206359.24], ["大家电", 151907.77], ["厨房电器", 94320.61]]`

---

## ✅ E05 · 各销售渠道的订单金额，分别占全站订单金额的百分之多少？请用百分数表示并保留两位小数。

- **维度**：query_type=占比计算 / aggregation=SUM / join=单表 / filter=标量子查询 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：34.586s（召回 0.002s / 生成 34.574s / 执行 0.01s）｜**token**：输入 1835 + 输出 1753 = 3588（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT channel AS 渠道, ROUND(SUM(total_amount) * 100.0 / (SELECT SUM(total_amount) FROM orders), 2) AS 占比 FROM orders GROUP BY channel
```
预期结果（6 行）：`[["线下门店", "19.51"], ["微信小程序", "12.47"], ["京东", "23.48"], ["抖音商城", "16.79"], ["品牌官网", "5.46"], ["天猫", "22.30"]]`

**模型生成 SQL**
```sql
SELECT
  o.channel AS 销售渠道,
  ROUND(COALESCE(SUM(o.total_amount), 0) * 100.0 / NULLIF((SELECT SUM(total_amount) FROM orders), 0), 2) AS 订单金额占比
FROM orders o
GROUP BY o.channel
ORDER BY 订单金额占比 DESC
LIMIT 500
```
实际结果：6 行：`[["京东", 23.48], ["天猫", 22.3], ["线下门店", 19.51], ["抖音商城", 16.79], ["微信小程序", 12.47], ["品牌官网", 5.46]]`

---

## ❌ E06 · 各会员等级客户的人均订单数是多少？请按人均订单数降序排列，保留两位小数。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('青铜会员', 4.2)，实际 ('青铜会员', 2.96)
- **耗时**：32.675s（召回 0.002s / 生成 32.668s / 执行 0.005s）｜**token**：输入 1695 + 输出 1625 = 3320（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, ROUND(COUNT(*) / COUNT(DISTINCT c.customer_id), 2) AS 人均订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 人均订单数 DESC
```
预期结果（4 行）：`[["铂金会员", "57.50"], ["黄金会员", "39.38"], ["白银会员", "17.54"], ["青铜会员", "4.20"]]`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, ROUND(COALESCE(SUM(total_orders), 0) / COUNT(customer_id), 2) AS 人均订单数 FROM customers GROUP BY member_level_name ORDER BY 人均订单数 DESC LIMIT 500
```
实际结果：4 行：`[["铂金会员", 57.5], ["黄金会员", 39.38], ["白银会员", 17.54], ["青铜会员", 2.96]]`

---

## ❌ E07 · 各一级商品分类的销售额，分别占全站销售额的百分之多少？请用百分数表示并保留两位小数，按占比降序排列。

- **维度**：query_type=占比计算 / aggregation=SUM / join=自关联 / filter=标量子查询 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行数不同：预期 10 行，实际 0 行
- **耗时**：239.03s（召回 0.001s / 生成 239.022s / 执行 0.007s）｜**token**：输入 1648 + 输出 2760 = 4408（1 次调用）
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
  c.name AS 一级分类,
  ROUND(SUM(oi.subtotal) * 100.0 / NULLIF((SELECT SUM(subtotal) FROM order_items), 0), 2) AS 占比
FROM order_items oi
JOIN categories c
  ON oi.category_id = c.category_id
WHERE c.level = 1
GROUP BY c.category_id, c.name
ORDER BY SUM(oi.subtotal) DESC
LIMIT 500
```
实际结果：0 行：`[]`

---
