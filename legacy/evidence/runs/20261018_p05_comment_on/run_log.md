# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-18 17:20:15
- 题目总数：12
- 整体准确率：**66.67%**

## ✅ B01 · 每个区域的商品销售额分别是多少元？请按销售额从高到低排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（7 行）
- **耗时**：19.501s（召回 0.002s / 生成 19.465s / 执行 0.034s）｜**token**：输入 2486 + 输出 762 = 3248（1 次调用）
- **召回**：3 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.region ORDER BY 销售额 DESC
```
预期结果（7 行）：`[["华东", "785168.16"], ["华南", "442742.81"], ["华北", "358973.72"], ["华中", "319695.14"], ["东北", "221234.36"], ["西南", "133594.24"], ["西北", "68289.74"]]`

**模型生成 SQL**
```sql
SELECT region AS 区域, SUM(goods_amount) AS 商品销售额 FROM orders GROUP BY region ORDER BY 商品销售额 DESC LIMIT 100
```
实际结果：7 行：`[["华东", 785168.16], ["华南", 442742.81], ["华北", 358973.72], ["华中", 319695.14], ["东北", 221234.36], ["西南", 133594.24], ["西北", 68289.74]]`

---

## ✅ B02 · 每个二级商品分类涉及多少个订单（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=三表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：17.956s（召回 0.002s / 生成 17.938s / 执行 0.016s）｜**token**：输入 2432 + 输出 652 = 3084（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(DISTINCT o.order_id) AS 订单数 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN orders o ON o.order_id = i.order_id GROUP BY c.name
```
预期结果（41 行）：`[["个护健康", 164], ["休闲零食", 700], ["健身器材", 70], ["儿童读物", 177], ["厨具餐具", 198], ["厨房电器", 118], ["啤酒洋酒", 119], ["大家电", 45], ["女装", 378], ["奶粉辅食", 122], ["家具", 17], ["家纺", 171], ["家装建材", 41], ["小说文学", 218], ["彩妆香水", 281], ["影音娱乐", 116], ["户外装备", 66], ["手机通讯", 111], ["教辅考试", 155], ["数码配件", 270], ["文娱乐器", 64], ["智能穿戴", 95], ["洗护清洁", 429], ["玩具乐器", 124], ["球类运动", 122], ["生活电器", 116], ["生鲜果蔬", 224], ["电脑办公",`

**模型生成 SQL**
```sql
SELECT c.name AS 二级分类名称, COUNT(DISTINCT oi.order_id) AS 订单数
FROM order_items oi
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY c.category_id, c.name
ORDER BY 订单数 DESC
LIMIT 100
```
实际结果：41 行：`[["休闲零食", 700], ["纸品湿巾", 489], ["洗护清洁", 429], ["女装", 378], ["面部护理", 313], ["粮油调味", 299], ["彩妆香水", 281], ["酒水饮料", 278], ["数码配件", 270], ["生鲜果蔬", 224], ["鞋靴", 223], ["小说文学", 218], ["饮料冲调", 208], ["男装", 201], ["厨具餐具", 198], ["童装童鞋", 195], ["儿童读物", 177], ["家纺", 171], ["个护健康", 164], ["运动服饰", 159], ["教辅考试", 155], ["玩具乐器", 124], ["奶粉辅食", 122], ["球类运动", 122], ["纸尿裤", 120], ["葡萄酒", 119], ["啤酒洋酒", 119], ["厨房`

---

## ✅ B03 · 各会员等级客户的购买件数分别是多少？请按件数降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：18.064s（召回 0.001s / 生成 18.033s / 执行 0.03s）｜**token**：输入 2415 + 输出 809 = 3224（1 次调用）
- **召回**：1 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, SUM(i.quantity) AS 购买件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 购买件数 DESC
```
预期结果（4 行）：`[["青铜会员", "5820"], ["白银会员", "4313"], ["黄金会员", "1269"], ["铂金会员", "298"]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, SUM(oi.quantity) AS 购买件数
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
GROUP BY c.member_level_name
ORDER BY 购买件数 DESC
LIMIT 100
```
实际结果：4 行：`[["青铜会员", 5820.0], ["白银会员", 4313.0], ["黄金会员", 1269.0], ["铂金会员", 298.0]]`

---

## ✅ B04 · 各销售渠道下每个二级分类的销售额分别是多少？请按渠道和销售额排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果正确 —— 结果集一致（246 行）
- **耗时**：55.337s（召回 0.001s / 生成 55.298s / 执行 0.038s）｜**token**：输入 2457 + 输出 2236 = 4693（1 次调用）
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
    o.channel AS 销售渠道,
    c.name AS 二级分类,
    SUM(oi.subtotal) AS 销售额
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY
    o.channel,
    c.category_id,
    c.name
ORDER BY
    销售渠道,
    销售额 DESC
LIMIT 1000
```
实际结果：246 行：`[["京东", "手机通讯", 145720.67], ["京东", "电脑办公", 75679.89], ["京东", "大家电", 35941.9], ["京东", "厨房电器", 27669.24], ["京东", "女装", 23135.02], ["京东", "面部护理", 18195.79], ["京东", "休闲零食", 16798.12], ["京东", "生活电器", 15776.94], ["京东", "影音娱乐", 14322.99], ["京东", "智能穿戴", 13448.35], ["京东", "家纺", 12853.69], ["京东", "鞋靴", 11377.39], ["京东", "奶粉辅食", 10590.43], ["京东", "男装", 9730.57], ["京东", "酒水饮料", 8875.47], ["京东", "运动服饰", 8292.`

---

## ✅ B05 · 每个区域各二级分类的购买件数分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（286 行）
- **耗时**：22.468s（召回 0.001s / 生成 22.427s / 执行 0.04s）｜**token**：输入 2484 + 输出 1126 = 3610（1 次调用）
- **召回**：3 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, cat.name AS 二级分类, SUM(i.quantity) AS 件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN categories cat ON cat.category_id = i.category_id GROUP BY c.region, cat.name
```
预期结果（286 行）：`[["华中", "教辅考试", "42"], ["华中", "彩妆香水", "67"], ["华中", "电脑办公", "11"], ["华中", "葡萄酒", "43"], ["华中", "女装", "92"], ["华中", "洗护清洁", "103"], ["华中", "休闲零食", "126"], ["华中", "男装", "35"], ["华中", "面部护理", "72"], ["华中", "健身器材", "31"], ["华中", "智能穿戴", "14"], ["华中", "运动服饰", "43"], ["华中", "奶粉辅食", "19"], ["华中", "小说文学", "53"], ["华中", "鞋靴", "53"], ["华中", "酒水饮料", "72"], ["华中", "数码配件", "66"], ["华中", "白酒", "27"], ["华中", "纸品`

**模型生成 SQL**
```sql
SELECT o.region AS region, c.name AS category_name, SUM(oi.quantity) AS purchase_quantity FROM orders o JOIN order_items oi ON o.order_id = oi.order_id JOIN categories c ON oi.category_id = c.category_id WHERE c.level = 2 GROUP BY o.region, c.category_id, c.name ORDER BY o.region, c.name, purchase_quantity DESC LIMIT 1000
```
实际结果：286 行：`[["东北", "个护健康", 32.0], ["东北", "休闲零食", 115.0], ["东北", "健身器材", 14.0], ["东北", "儿童读物", 16.0], ["东北", "厨具餐具", 40.0], ["东北", "厨房电器", 16.0], ["东北", "啤酒洋酒", 18.0], ["东北", "大家电", 6.0], ["东北", "女装", 39.0], ["东北", "奶粉辅食", 14.0], ["东北", "家具", 2.0], ["东北", "家纺", 22.0], ["东北", "家装建材", 5.0], ["东北", "小说文学", 40.0], ["东北", "彩妆香水", 47.0], ["东北", "影音娱乐", 22.0], ["东北", "户外装备", 9.0], ["东北", "手机通讯", 18.0], ["东北", "教辅考试"`

---

## 💥 B06 · 各会员等级客户购买的商品一共涉及多少个不同品牌（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=四表 / filter=无 / time=无 / group_order=单维分组
- **判定**：执行失败 —— SQL 执行错误：(1055, "Expression #1 of ORDER BY clause is not in GROUP BY clause and contains nonaggregated column 'business_v2.c.member_level' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")
- **耗时**：26.396s（召回 0.001s / 生成 26.389s / 执行 0.005s）｜**token**：输入 2415 + 输出 1184 = 3599（1 次调用）
- **召回**：1 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 品牌数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = i.product_id GROUP BY c.member_level_name
```
预期结果（4 行）：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 不同品牌数
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p ON oi.product_id = p.product_id
GROUP BY c.member_level_name
ORDER BY c.member_level ASC
LIMIT 100
```
实际结果：0 行：`[]`
执行错误：`SQL 执行错误：(1055, "Expression #1 of ORDER BY clause is not in GROUP BY clause and contains nonaggregated column 'business_v2.c.member_level' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")`

---

## ✅ B07 · 各个一级商品分类的销售额分别是多少元？请按销售额从高到低排列（分类表是两级的，注意一级与二级的关系）。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=自关联 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（10 行）
- **耗时**：37.057s（召回 0.001s / 生成 37.036s / 执行 0.021s）｜**token**：输入 2418 + 输出 1847 = 4265（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 销售额 DESC
```
预期结果（10 行）：`[["数码", "1049200.00"], ["家电", "327212.50"], ["服饰", "214470.92"], ["美妆", "165838.33"], ["食品", "156556.47"], ["母婴", "121975.30"], ["酒水", "85882.39"], ["家居", "85643.56"], ["运动", "78607.52"], ["图书", "44311.18"]]`

**模型生成 SQL**
```sql
SELECT c1.name AS category_name, COALESCE(SUM(oi.subtotal), 0) AS sales_amount FROM order_items oi JOIN categories c2 ON oi.category_id = c2.category_id JOIN categories c1 ON c2.parent_id = c1.category_id WHERE c1.level = 1 AND c2.level = 2 GROUP BY c1.category_id, c1.name ORDER BY sales_amount DESC LIMIT 100
```
实际结果：10 行：`[["数码", 1049200.0], ["家电", 327212.5], ["服饰", 214470.92], ["美妆", 165838.33], ["食品", 156556.47], ["母婴", 121975.3], ["酒水", 85882.39], ["家居", 85643.56], ["运动", 78607.52], ["图书", 44311.18]]`

---

## ✅ C05 · 每个会员等级在各区域分别有多少位客户？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（21 行）
- **耗时**：16.98s（召回 0.001s / 生成 16.973s / 执行 0.005s）｜**token**：输入 2507 + 输出 771 = 3278（1 次调用）
- **召回**：4 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(*) AS 客户数 FROM customers GROUP BY member_level_name, region
```
预期结果（21 行）：`[["铂金会员", "华中", 1], ["白银会员", "西北", 7], ["黄金会员", "华东", 5], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["黄金会员", "华南", 3], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["黄金会员", "华中", 1], ["青铜会员", "华北", 166], ["青铜会员", "华东", 266], ["白银会员", "东北", 11], ["青铜会员", "华南", 185], ["青铜会员", "华中", 91], ["白银会员", "西南", 5], ["青铜会员", "西南", 68], ["青铜会员", "东北", 79], ["黄金会员", "华北", 2], ["黄金会员", "东北", 2], ["青铜会员", "西北", 30], ["铂金`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(customer_id) AS 客户数 FROM customers GROUP BY member_level_name, region ORDER BY member_level_name, 客户数 DESC LIMIT 100
```
实际结果：21 行：`[["白银会员", "华东", 32], ["白银会员", "华南", 17], ["白银会员", "华北", 16], ["白银会员", "华中", 12], ["白银会员", "东北", 11], ["白银会员", "西北", 7], ["白银会员", "西南", 5], ["铂金会员", "华中", 1], ["铂金会员", "华东", 1], ["青铜会员", "华东", 266], ["青铜会员", "华南", 185], ["青铜会员", "华北", 166], ["青铜会员", "华中", 91], ["青铜会员", "东北", 79], ["青铜会员", "西南", 68], ["青铜会员", "西北", 30], ["黄金会员", "华东", 5], ["黄金会员", "华南", 3], ["黄金会员", "华北", 2], ["黄金会员", "东北", 2], ["黄金`

---

## ✅ D01 · 销售额最高的 5 个二级商品分类，请给出分类名称和销售额。

- **维度**：query_type=TopN / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（5 行）
- **耗时**：19.491s（召回 0.002s / 生成 19.47s / 执行 0.019s）｜**token**：输入 2566 + 输出 878 = 3444（1 次调用）
- **召回**：7 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN categories c ON c.category_id = i.category_id GROUP BY c.category_id, c.name ORDER BY 销售额 DESC LIMIT 5
```
预期结果（5 行）：`[["手机通讯", "454525.24"], ["电脑办公", "325461.48"], ["影音娱乐", "206359.24"], ["大家电", "151907.77"], ["厨房电器", "94320.61"]]`

**模型生成 SQL**
```sql
SELECT c.name AS 分类名称, SUM(oi.subtotal) AS total_sales FROM order_items oi JOIN categories c ON oi.category_id = c.category_id WHERE c.level = 2 GROUP BY c.category_id, c.name ORDER BY total_sales DESC LIMIT 5
```
实际结果：5 行：`[["手机通讯", 454525.24], ["电脑办公", 325461.48], ["影音娱乐", 206359.24], ["大家电", 151907.77], ["厨房电器", 94320.61]]`

---

## 💥 E05 · 各销售渠道的订单金额，分别占全站订单金额的百分之多少？请用百分数表示并保留两位小数。

- **维度**：query_type=占比计算 / aggregation=SUM / join=单表 / filter=标量子查询 / time=无 / group_order=单维分组
- **判定**：执行失败 —— SQL 执行错误：(1055, "Expression #2 of SELECT list is not in GROUP BY clause and contains nonaggregated column 't.total_amount' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")
- **耗时**：23.412s（召回 0.002s / 生成 23.403s / 执行 0.007s）｜**token**：输入 2606 + 输出 1206 = 3812（1 次调用）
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
  o.channel AS sales_channel,
  COALESCE(ROUND(SUM(o.total_amount) * 100.0 / NULLIF(t.total_amount, 0), 2), 0) AS percentage
FROM orders o
CROSS JOIN (
  SELECT SUM(total_amount) AS total_amount
  FROM orders
) t
GROUP BY o.channel
ORDER BY percentage DESC
LIMIT 100
```
实际结果：0 行：`[]`
执行错误：`SQL 执行错误：(1055, "Expression #2 of SELECT list is not in GROUP BY clause and contains nonaggregated column 't.total_amount' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")`

---

## ❌ E06 · 各会员等级客户的人均订单数是多少？请按人均订单数降序排列，保留两位小数。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('青铜会员', 4.2)，实际 ('青铜会员', 2.96)
- **耗时**：26.883s（召回 0.001s / 生成 26.876s / 执行 0.005s）｜**token**：输入 2466 + 输出 1324 = 3790（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, ROUND(COUNT(*) / COUNT(DISTINCT c.customer_id), 2) AS 人均订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 人均订单数 DESC
```
预期结果（4 行）：`[["铂金会员", "57.50"], ["黄金会员", "39.38"], ["白银会员", "17.54"], ["青铜会员", "4.20"]]`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, ROUND(SUM(total_orders) / COUNT(*), 2) AS 人均订单数 FROM customers GROUP BY member_level_name ORDER BY 人均订单数 DESC LIMIT 100
```
实际结果：4 行：`[["铂金会员", 57.5], ["黄金会员", 39.38], ["白银会员", 17.54], ["青铜会员", 2.96]]`

---

## ❌ E07 · 各一级商品分类的销售额，分别占全站销售额的百分之多少？请用百分数表示并保留两位小数，按占比降序排列。

- **维度**：query_type=占比计算 / aggregation=SUM / join=自关联 / filter=标量子查询 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('图书', 1.9)，实际 ('图书', 44311.18, 1.9)
- **耗时**：78.254s（召回 0.001s / 生成 78.228s / 执行 0.025s）｜**token**：输入 2419 + 输出 3742 = 6161（1 次调用）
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
    c1.name AS 一级分类名称,
    ROUND(SUM(oi.subtotal), 2) AS 销售额,
    ROUND(SUM(oi.subtotal) * 100.0 / NULLIF((SELECT SUM(subtotal) FROM order_items), 0), 2) AS 销售占比
FROM order_items oi
JOIN categories c2 ON oi.category_id = c2.category_id
JOIN categories c1 ON c2.parent_id = c1.category_id AND c1.level = 1
GROUP BY c1.category_id, c1.name
ORDER BY 销售占比 DESC
LIMIT 100
```
实际结果：10 行：`[["数码", 1049200.0, 45.04], ["家电", 327212.5, 14.05], ["服饰", 214470.92, 9.21], ["美妆", 165838.33, 7.12], ["食品", 156556.47, 6.72], ["母婴", 121975.3, 5.24], ["酒水", 85882.39, 3.69], ["家居", 85643.56, 3.68], ["运动", 78607.52, 3.37], ["图书", 44311.18, 1.9]]`

---
