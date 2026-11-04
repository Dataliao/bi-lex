# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-18 18:02:02
- 题目总数：34
- 整体准确率：**91.18%**

## ✅ A01 · 各订单状态下的商品购买件数分别是多少？请按件数从高到低排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：17.592s（召回 0.002s / 生成 17.539s / 执行 0.05s）｜**token**：输入 1659 + 输出 837 = 2496（1 次调用）
- **召回**：1 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.order_status AS 订单状态, SUM(i.quantity) AS 购买件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id GROUP BY o.order_status ORDER BY 购买件数 DESC
```
预期结果（6 行）：`[["已完成", "10075"], ["已取消", "704"], ["已退款", "689"], ["已发货", "183"], ["待付款", "25"], ["已付款", "24"]]`

**模型生成 SQL**
```sql
SELECT o.order_status, COALESCE(SUM(oi.quantity), 0) AS item_quantity
FROM orders o
LEFT JOIN order_items oi ON o.order_id = oi.order_id
GROUP BY o.order_status
ORDER BY item_quantity DESC
LIMIT 500
```
实际结果：6 行：`[["已完成", 10075.0], ["已取消", 704.0], ["已退款", 689.0], ["已发货", 183.0], ["待付款", 25.0], ["已付款", 24.0]]`

---

## ✅ A02 · 每个商品品类（二级分类）的销量（件数）分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：32.542s（召回 0.001s / 生成 32.522s / 执行 0.019s）｜**token**：输入 1634 + 输出 1474 = 3108（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, SUM(i.quantity) AS 销量 FROM order_items i JOIN categories c ON c.category_id = i.category_id GROUP BY c.name
```
预期结果（41 行）：`[["洗护清洁", "645"], ["健身器材", "111"], ["鞋靴", "325"], ["影音娱乐", "190"], ["智能穿戴", "159"], ["生鲜果蔬", "341"], ["面部护理", "505"], ["女装", "577"], ["纸品湿巾", "740"], ["数码配件", "409"], ["个护健康", "249"], ["休闲零食", "1081"], ["白酒", "106"], ["球类运动", "180"], ["葡萄酒", "190"], ["手机通讯", "197"], ["运动服饰", "241"], ["粮油调味", "466"], ["酒水饮料", "454"], ["童装童鞋", "300"], ["小说文学", "364"], ["厨具餐具", "346"], ["饮料冲调", "299"], ["玩具乐器", "178"`

**模型生成 SQL**
```sql
SELECT c.name AS 商品品类, SUM(oi.quantity) AS 销量件数
FROM order_items oi
JOIN products p ON oi.product_id = p.product_id
JOIN categories c ON p.category_id = c.category_id
WHERE c.level = 2
GROUP BY c.category_id, c.name
ORDER BY 销量件数 DESC
LIMIT 500
```
实际结果：41 行：`[["休闲零食", 1081.0], ["纸品湿巾", 740.0], ["洗护清洁", 645.0], ["女装", 577.0], ["面部护理", 505.0], ["彩妆香水", 479.0], ["粮油调味", 466.0], ["酒水饮料", 454.0], ["数码配件", 409.0], ["小说文学", 364.0], ["厨具餐具", 346.0], ["生鲜果蔬", 341.0], ["鞋靴", 325.0], ["男装", 308.0], ["童装童鞋", 300.0], ["饮料冲调", 299.0], ["儿童读物", 289.0], ["个护健康", 249.0], ["教辅考试", 243.0], ["运动服饰", 241.0], ["家纺", 241.0], ["手机通讯", 197.0], ["影音娱乐", 190.0], ["葡萄酒", 190.0],`

---

## ✅ A03 · 各会员等级客户一共下了多少笔订单？请按订单数降序排列。

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：11.814s（召回 0.001s / 生成 11.805s / 执行 0.008s）｜**token**：输入 1690 + 输出 636 = 2326（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(*) AS 订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 订单数 DESC
```
预期结果（4 行）：`[["青铜会员", 2619], ["白银会员", 1754], ["黄金会员", 512], ["铂金会员", 115]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(o.order_id) AS 订单数 FROM customers c JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 订单数 DESC LIMIT 500
```
实际结果：4 行：`[["青铜会员", 2619], ["白银会员", 1754], ["黄金会员", 512], ["铂金会员", 115]]`

---

## ✅ A04 · 各销售渠道的订单数和购买件数分别是多少？请按订单数降序排列。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：31.797s（召回 0.001s / 生成 31.785s / 执行 0.01s）｜**token**：输入 1733 + 输出 1405 = 3138（1 次调用）
- **召回**：4 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, COUNT(DISTINCT o.order_id) AS 订单数, SUM(i.quantity) AS 购买件数 FROM orders o JOIN order_items i ON i.order_id = o.order_id GROUP BY o.channel ORDER BY 订单数 DESC
```
预期结果（6 行）：`[["京东", 1194, "2720"], ["天猫", 1121, "2524"], ["线下门店", 875, "2019"], ["抖音商城", 864, "2097"], ["微信小程序", 637, "1554"], ["品牌官网", 309, "786"]]`

**模型生成 SQL**
```sql
SELECT o.channel AS channel, COUNT(o.order_id) AS order_count, COALESCE(SUM(o.item_count), 0) AS item_count FROM orders o GROUP BY o.channel ORDER BY order_count DESC LIMIT 500
```
实际结果：6 行：`[["京东", 1194, 2720.0], ["天猫", 1121, 2524.0], ["线下门店", 875, 2019.0], ["抖音商城", 864, 2097.0], ["微信小程序", 637, 1554.0], ["品牌官网", 309, 786.0]]`

---

## ✅ A05 · 各销售渠道的支付金额合计是多少元？请按金额降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：11.852s（召回 0.001s / 生成 11.844s / 执行 0.007s）｜**token**：输入 1832 + 输出 546 = 2378（1 次调用）
- **召回**：8 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, ROUND(SUM(p.amount), 2) AS 支付金额合计 FROM orders o JOIN payments p ON p.order_id = o.order_id GROUP BY o.channel ORDER BY 支付金额合计 DESC
```
预期结果（6 行）：`[["京东", "520978.94"], ["天猫", "484124.57"], ["线下门店", "432775.54"], ["抖音商城", "378773.89"], ["微信小程序", "274976.40"], ["品牌官网", "121193.47"]]`

**模型生成 SQL**
```sql
SELECT channel AS 销售渠道, COALESCE(SUM(paid_amount), 0) AS 支付金额合计 FROM orders GROUP BY channel ORDER BY 支付金额合计 DESC LIMIT 500
```
实际结果：6 行：`[["京东", 520978.94], ["天猫", 484124.57], ["线下门店", 432775.54], ["抖音商城", 378773.89], ["微信小程序", 274976.4], ["品牌官网", 121193.47]]`

---

## ✅ A06 · 下单数量最多的 15 位客户，请给出客户姓名和订单数。

- **维度**：query_type=TopN / aggregation=COUNT / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（15 行）
- **耗时**：36.034s（召回 0.001s / 生成 36.03s / 执行 0.003s）｜**token**：输入 1773 + 输出 1681 = 3454（1 次调用）
- **召回**：7 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.customer_name AS 客户, COUNT(*) AS 订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY 订单数 DESC LIMIT 15
```
预期结果（15 行）：`[["钱芳", 116], ["彭雪", 108], ["胡伟东", 93], ["黄雪", 75], ["余伟东", 70], ["孟伟", 67], ["崔婉婷", 60], ["侯语嫣", 56], ["潘杰", 54], ["郝思琪", 52], ["侯勇", 49], ["尹晓雯", 47], ["许玲", 45], ["杜佳怡", 44], ["任刚", 44]]`

**模型生成 SQL**
```sql
SELECT customer_name AS 客户姓名, total_orders AS 订单数 FROM customers ORDER BY total_orders DESC LIMIT 15
```
实际结果：15 行：`[["钱芳", 116], ["彭雪", 108], ["胡伟东", 93], ["黄雪", 75], ["余伟东", 70], ["孟伟", 67], ["崔婉婷", 60], ["侯语嫣", 56], ["潘杰", 54], ["郝思琪", 52], ["侯勇", 49], ["尹晓雯", 47], ["许玲", 45], ["杜佳怡", 44], ["任刚", 44]]`

---

## ✅ B01 · 每个区域的商品销售额分别是多少元？请按销售额从高到低排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（7 行）
- **耗时**：24.713s（召回 0.003s / 生成 24.701s / 执行 0.009s）｜**token**：输入 1715 + 输出 1127 = 2842（1 次调用）
- **召回**：3 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.region ORDER BY 销售额 DESC
```
预期结果（7 行）：`[["华东", "785168.16"], ["华南", "442742.81"], ["华北", "358973.72"], ["华中", "319695.14"], ["东北", "221234.36"], ["西南", "133594.24"], ["西北", "68289.74"]]`

**模型生成 SQL**
```sql
SELECT o.region AS 区域, SUM(o.goods_amount) AS 商品销售额 FROM orders o GROUP BY o.region ORDER BY 商品销售额 DESC LIMIT 500
```
实际结果：7 行：`[["华东", 785168.16], ["华南", 442742.81], ["华北", 358973.72], ["华中", 319695.14], ["东北", 221234.36], ["西南", 133594.24], ["西北", 68289.74]]`

---

## ✅ B02 · 每个二级商品分类涉及多少个订单（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=三表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：30.931s（召回 0.001s / 生成 30.915s / 执行 0.015s）｜**token**：输入 1661 + 输出 1530 = 3191（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(DISTINCT o.order_id) AS 订单数 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN orders o ON o.order_id = i.order_id GROUP BY c.name
```
预期结果（41 行）：`[["个护健康", 164], ["休闲零食", 700], ["健身器材", 70], ["儿童读物", 177], ["厨具餐具", 198], ["厨房电器", 118], ["啤酒洋酒", 119], ["大家电", 45], ["女装", 378], ["奶粉辅食", 122], ["家具", 17], ["家纺", 171], ["家装建材", 41], ["小说文学", 218], ["彩妆香水", 281], ["影音娱乐", 116], ["户外装备", 66], ["手机通讯", 111], ["教辅考试", 155], ["数码配件", 270], ["文娱乐器", 64], ["智能穿戴", 95], ["洗护清洁", 429], ["玩具乐器", 124], ["球类运动", 122], ["生活电器", 116], ["生鲜果蔬", 224], ["电脑办公",`

**模型生成 SQL**
```sql
SELECT c.name AS category_name, COUNT(DISTINCT oi.order_id) AS order_count FROM order_items oi JOIN categories c ON oi.category_id = c.category_id WHERE c.level = 2 GROUP BY c.category_id, c.name ORDER BY order_count DESC LIMIT 500
```
实际结果：41 行：`[["休闲零食", 700], ["纸品湿巾", 489], ["洗护清洁", 429], ["女装", 378], ["面部护理", 313], ["粮油调味", 299], ["彩妆香水", 281], ["酒水饮料", 278], ["数码配件", 270], ["生鲜果蔬", 224], ["鞋靴", 223], ["小说文学", 218], ["饮料冲调", 208], ["男装", 201], ["厨具餐具", 198], ["童装童鞋", 195], ["儿童读物", 177], ["家纺", 171], ["个护健康", 164], ["运动服饰", 159], ["教辅考试", 155], ["玩具乐器", 124], ["奶粉辅食", 122], ["球类运动", 122], ["纸尿裤", 120], ["葡萄酒", 119], ["啤酒洋酒", 119], ["厨房`

---

## ✅ B03 · 各会员等级客户的购买件数分别是多少？请按件数降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：14.553s（召回 0.001s / 生成 14.526s / 执行 0.026s）｜**token**：输入 1644 + 输出 670 = 2314（1 次调用）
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
- **耗时**：27.026s（召回 0.001s / 生成 26.99s / 执行 0.034s）｜**token**：输入 1686 + 输出 1238 = 2924（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, c.name AS 二级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN categories c ON c.category_id = i.category_id GROUP BY o.channel, c.name ORDER BY o.channel, 销售额 DESC
```
预期结果（246 行）：`[["京东", "手机通讯", "145720.67"], ["京东", "电脑办公", "75679.89"], ["京东", "大家电", "35941.90"], ["京东", "厨房电器", "27669.24"], ["京东", "女装", "23135.02"], ["京东", "面部护理", "18195.79"], ["京东", "休闲零食", "16798.12"], ["京东", "生活电器", "15776.94"], ["京东", "影音娱乐", "14322.99"], ["京东", "智能穿戴", "13448.35"], ["京东", "家纺", "12853.69"], ["京东", "鞋靴", "11377.39"], ["京东", "奶粉辅食", "10590.43"], ["京东", "男装", "9730.57"], ["京东", "酒水饮料", "`

**模型生成 SQL**
```sql
SELECT o.channel AS 销售渠道, c.name AS 二级分类, SUM(oi.subtotal) AS 销售额
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY o.channel, c.name
ORDER BY o.channel, SUM(oi.subtotal) DESC
LIMIT 500
```
实际结果：246 行：`[["京东", "手机通讯", 145720.67], ["京东", "电脑办公", 75679.89], ["京东", "大家电", 35941.9], ["京东", "厨房电器", 27669.24], ["京东", "女装", 23135.02], ["京东", "面部护理", 18195.79], ["京东", "休闲零食", 16798.12], ["京东", "生活电器", 15776.94], ["京东", "影音娱乐", 14322.99], ["京东", "智能穿戴", 13448.35], ["京东", "家纺", 12853.69], ["京东", "鞋靴", 11377.39], ["京东", "奶粉辅食", 10590.43], ["京东", "男装", 9730.57], ["京东", "酒水饮料", 8875.47], ["京东", "运动服饰", 8292.`

---

## ✅ B05 · 每个区域各二级分类的购买件数分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（286 行）
- **耗时**：17.611s（召回 0.002s / 生成 17.573s / 执行 0.036s）｜**token**：输入 1713 + 输出 711 = 2424（1 次调用）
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
    SUM(oi.quantity) AS 购买件数
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY
    o.region,
    c.name
ORDER BY
    o.region,
    c.name
LIMIT 500
```
实际结果：286 行：`[["东北", "个护健康", 32.0], ["东北", "休闲零食", 115.0], ["东北", "健身器材", 14.0], ["东北", "儿童读物", 16.0], ["东北", "厨具餐具", 40.0], ["东北", "厨房电器", 16.0], ["东北", "啤酒洋酒", 18.0], ["东北", "大家电", 6.0], ["东北", "女装", 39.0], ["东北", "奶粉辅食", 14.0], ["东北", "家具", 2.0], ["东北", "家纺", 22.0], ["东北", "家装建材", 5.0], ["东北", "小说文学", 40.0], ["东北", "彩妆香水", 47.0], ["东北", "影音娱乐", 22.0], ["东北", "户外装备", 9.0], ["东北", "手机通讯", 18.0], ["东北", "教辅考试"`

---

## ✅ B06 · 各会员等级客户购买的商品一共涉及多少个不同品牌（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=四表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：24.767s（召回 0.001s / 生成 24.731s / 执行 0.034s）｜**token**：输入 1644 + 输出 1157 = 2801（1 次调用）
- **召回**：1 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 品牌数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = i.product_id GROUP BY c.member_level_name
```
预期结果（4 行）：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 不同品牌数 FROM customers c JOIN orders o ON c.customer_id = o.customer_id JOIN order_items oi ON o.order_id = oi.order_id JOIN products p ON oi.product_id = p.product_id GROUP BY c.member_level_name ORDER BY c.member_level_name LIMIT 500
```
实际结果：4 行：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

---

## ✅ B07 · 各个一级商品分类的销售额分别是多少元？请按销售额从高到低排列（分类表是两级的，注意一级与二级的关系）。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=自关联 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（10 行）
- **耗时**：72.611s（召回 0.001s / 生成 72.511s / 执行 0.099s）｜**token**：输入 1647 + 输出 3348 = 4995（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 销售额 DESC
```
预期结果（10 行）：`[["数码", "1049200.00"], ["家电", "327212.50"], ["服饰", "214470.92"], ["美妆", "165838.33"], ["食品", "156556.47"], ["母婴", "121975.30"], ["酒水", "85882.39"], ["家居", "85643.56"], ["运动", "78607.52"], ["图书", "44311.18"]]`

**模型生成 SQL**
```sql
SELECT t.name AS 一级分类, COALESCE(SUM(m.subtotal), 0) AS 销售额
FROM categories t
LEFT JOIN (
    SELECT oi.subtotal,
           CASE WHEN c.level = 1 THEN c.category_id ELSE c.parent_id END AS top_category_id
    FROM order_items oi
    JOIN categories c ON c.category_id = oi.category_id
) m ON m.top_category_id = t.category_id
WHERE t.level = 1
GROUP BY t.category_id, t.name
ORDER BY 销售额 DESC
LIMIT 500
```
实际结果：10 行：`[["数码", 1049200.0], ["家电", 327212.5], ["服饰", 214470.92], ["美妆", 165838.33], ["食品", 156556.47], ["母婴", 121975.3], ["酒水", 85882.39], ["家居", 85643.56], ["运动", 78607.52], ["图书", 44311.18]]`

---

## ✅ B08 · 各渠道下每个品牌的商品销售额分别是多少元？请按销售额降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果正确 —— 结果集一致（299 行）
- **耗时**：18.765s（召回 0.001s / 生成 18.728s / 执行 0.036s）｜**token**：输入 1686 + 输出 864 = 2550（1 次调用）
- **召回**：2 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, b.name AS 品牌, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN products p ON p.product_id = i.product_id JOIN brands b ON b.brand_id = p.brand_id GROUP BY o.channel, b.name ORDER BY 销售额 DESC
```
预期结果（299 行）：`[["京东", "星辰", "119340.26"], ["天猫", "启元", "84913.30"], ["线下门店", "格物", "71330.13"], ["抖音商城", "启元", "61049.56"], ["线下门店", "启元", "60142.22"], ["天猫", "格物", "56679.58"], ["线下门店", "云川", "54177.37"], ["京东", "清风", "53498.43"], ["天猫", "云川", "49267.95"], ["京东", "格物", "45029.99"], ["京东", "睿科", "44556.88"], ["天猫", "星辰", "41624.69"], ["微信小程序", "启元", "40410.79"], ["线下门店", "清风", "38514.58"], ["天猫", "清风", "36283.6`

**模型生成 SQL**
```sql
SELECT o.channel AS 销售渠道, b.name AS 品牌, SUM(oi.subtotal) AS 销售额
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN products p ON oi.product_id = p.product_id
JOIN brands b ON p.brand_id = b.brand_id
GROUP BY o.channel, b.name
ORDER BY 销售额 DESC
LIMIT 500
```
实际结果：299 行：`[["京东", "星辰", 119340.26], ["天猫", "启元", 84913.3], ["线下门店", "格物", 71330.13], ["抖音商城", "启元", 61049.56], ["线下门店", "启元", 60142.22], ["天猫", "格物", 56679.58], ["线下门店", "云川", 54177.37], ["京东", "清风", 53498.43], ["天猫", "云川", 49267.95], ["京东", "格物", 45029.99], ["京东", "睿科", 44556.88], ["天猫", "星辰", 41624.69], ["微信小程序", "启元", 40410.79], ["线下门店", "清风", 38514.58], ["天猫", "清风", 36283.65], ["微信小程序", "睿科", 30936.18],`

---

## ✅ C01 · 按订单状态和销售渠道两个维度统计，各有多少笔订单？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（33 行）
- **耗时**：10.945s（召回 0.002s / 生成 10.936s / 执行 0.007s）｜**token**：输入 1768 + 输出 442 = 2210（1 次调用）
- **召回**：5 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT order_status AS 订单状态, channel AS 渠道, COUNT(*) AS 订单数 FROM orders GROUP BY order_status, channel
```
预期结果（33 行）：`[["已完成", "线下门店", 745], ["已完成", "微信小程序", 554], ["已完成", "京东", 1031], ["已完成", "抖音商城", 737], ["已取消", "微信小程序", 34], ["已退款", "品牌官网", 18], ["已完成", "天猫", 954], ["已退款", "线下门店", 51], ["已取消", "线下门店", 48], ["已退款", "京东", 67], ["已退款", "抖音商城", 64], ["已完成", "品牌官网", 273], ["已取消", "天猫", 65], ["已取消", "京东", 72], ["已退款", "微信小程序", 32], ["已退款", "天猫", 79], ["已取消", "抖音商城", 47], ["已取消", "品牌官网", 15], ["已发货", "微信小程序", 15], [`

**模型生成 SQL**
```sql
SELECT order_status AS 订单状态, channel AS 销售渠道, COUNT(*) AS 订单数 FROM orders GROUP BY order_status, channel ORDER BY 订单数 DESC LIMIT 500
```
实际结果：33 行：`[["已完成", "京东", 1031], ["已完成", "天猫", 954], ["已完成", "线下门店", 745], ["已完成", "抖音商城", 737], ["已完成", "微信小程序", 554], ["已完成", "品牌官网", 273], ["已退款", "天猫", 79], ["已取消", "京东", 72], ["已退款", "京东", 67], ["已取消", "天猫", 65], ["已退款", "抖音商城", 64], ["已退款", "线下门店", 51], ["已取消", "线下门店", 48], ["已取消", "抖音商城", 47], ["已取消", "微信小程序", 34], ["已退款", "微信小程序", 32], ["已发货", "线下门店", 28], ["已发货", "京东", 21], ["已退款", "品牌官网", 18], ["已发`

---

## ✅ C02 · 各订单状态分别有多少笔订单、订单金额合计是多少元？

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=单表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：12.061s（召回 0.002s / 生成 12.05s / 执行 0.009s）｜**token**：输入 1824 + 输出 555 = 2379（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT order_status AS 订单状态, COUNT(*) AS 订单数, ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders GROUP BY order_status
```
预期结果（6 行）：`[["已付款", 12, "9990.96"], ["已发货", 93, "63765.39"], ["已取消", 281, "117711.74"], ["已完成", 4294, "2014947.62"], ["已退款", 311, "124118.84"], ["待付款", 9, "6416.92"]]`

**模型生成 SQL**
```sql
SELECT order_status AS 订单状态, COUNT(*) AS 订单数量, COALESCE(SUM(total_amount), 0) AS 订单金额合计 FROM orders GROUP BY order_status LIMIT 500
```
实际结果：6 行：`[["已付款", 12, 9990.96], ["已发货", 93, 63765.39], ["已取消", 281, 117711.74], ["已完成", 4294, 2014947.62], ["已退款", 311, 124118.84], ["待付款", 9, 6416.92]]`

---

## ✅ C03 · 每年新注册的客户有多少人？请按年份从早到晚排列。

- **维度**：query_type=时间序列 / aggregation=COUNT / join=单表 / filter=无 / time=按年 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（3 行）
- **耗时**：14.27s（召回 0.001s / 生成 14.265s / 执行 0.004s）｜**token**：输入 1631 + 输出 642 = 2273（1 次调用）
- **召回**：0 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT YEAR(register_at) AS 年份, COUNT(*) AS 客户数 FROM customers GROUP BY 年份 ORDER BY 年份
```
预期结果（3 行）：`[[2024, 244], [2025, 396], [2026, 360]]`

**模型生成 SQL**
```sql
SELECT YEAR(register_at) AS 年份, COUNT(*) AS 客户人数 FROM customers WHERE register_at IS NOT NULL GROUP BY YEAR(register_at) ORDER BY 年份 ASC LIMIT 500
```
实际结果：3 行：`[[2024, 244], [2025, 396], [2026, 360]]`

---

## ✅ C04 · 商品分为在售和已下架两组，各有多少个商品？请分别用“在售”“已下架”标注。

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=条件表达式 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（2 行）
- **耗时**：23.156s（召回 0.001s / 生成 23.149s / 执行 0.005s）｜**token**：输入 1643 + 输出 1168 = 2811（1 次调用）
- **召回**：0 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END AS 状态, COUNT(*) AS 商品数 FROM products GROUP BY 状态
```
预期结果（2 行）：`[["已下架", 7], ["在售", 293]]`

**模型生成 SQL**
```sql
SELECT CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END AS 商品状态, COUNT(*) AS 商品数量 FROM products GROUP BY CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END ORDER BY CASE WHEN 商品状态 = '在售' THEN 0 ELSE 1 END LIMIT 500
```
实际结果：2 行：`[["在售", 293], ["已下架", 7]]`

---

## ✅ C05 · 每个会员等级在各区域分别有多少位客户？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（21 行）
- **耗时**：21.536s（召回 0.002s / 生成 21.53s / 执行 0.004s）｜**token**：输入 1736 + 输出 865 = 2601（1 次调用）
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

## ✅ C06 · 各二级分类的商品数量和平均标价分别是多少？请按平均标价降序排列。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：16.129s（召回 0.001s / 生成 16.12s / 执行 0.007s）｜**token**：输入 1726 + 输出 674 = 2400（1 次调用）
- **召回**：5 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(*) AS 商品数, ROUND(AVG(p.price), 2) AS 平均标价 FROM products p JOIN categories c ON c.category_id = p.category_id GROUP BY c.name ORDER BY 平均标价 DESC
```
预期结果（41 行）：`[["电脑办公", 9, "3468.49"], ["手机通讯", 7, "2376.96"], ["大家电", 9, "2138.64"], ["家具", 7, "888.91"], ["影音娱乐", 8, "660.88"], ["生活电器", 9, "417.23"], ["厨房电器", 9, "416.68"], ["白酒", 6, "330.23"], ["智能穿戴", 8, "327.48"], ["奶粉辅食", 6, "277.56"], ["箱包", 7, "226.16"], ["鞋靴", 7, "198.00"], ["啤酒洋酒", 6, "194.63"], ["玩具乐器", 7, "194.31"], ["健身器材", 7, "194.10"], ["文娱乐器", 6, "192.20"], ["女装", 9, "188.87"], ["户外装备", 7, "186`

**模型生成 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(p.product_id) AS 商品数量, AVG(p.price) AS 平均标价
FROM categories c
JOIN products p ON p.category_id = c.category_id
WHERE c.level = 2
GROUP BY c.category_id, c.name
ORDER BY 平均标价 DESC
LIMIT 500
```
实际结果：41 行：`[["电脑办公", 9, 3468.487778], ["手机通讯", 7, 2376.961429], ["大家电", 9, 2138.637778], ["家具", 7, 888.912857], ["影音娱乐", 8, 660.875], ["生活电器", 9, 417.233333], ["厨房电器", 9, 416.684444], ["白酒", 6, 330.23], ["智能穿戴", 8, 327.47625], ["奶粉辅食", 6, 277.558333], ["箱包", 7, 226.157143], ["鞋靴", 7, 197.995714], ["啤酒洋酒", 6, 194.631667], ["玩具乐器", 7, 194.312857], ["健身器材", 7, 194.097143], ["文娱乐器", 6, 192.198333], ["女装", 9, 188`

---

## ✅ D01 · 销售额最高的 5 个二级商品分类，请给出分类名称和销售额。

- **维度**：query_type=TopN / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（5 行）
- **耗时**：22.248s（召回 0.002s / 生成 22.229s / 执行 0.017s）｜**token**：输入 1795 + 输出 1106 = 2901（1 次调用）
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

## ✅ D02 · 客户数量最多的 5 个城市，分别有多少位客户？

- **维度**：query_type=TopN / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（5 行）
- **耗时**：6.2s（召回 0.001s / 生成 6.195s / 执行 0.003s）｜**token**：输入 1779 + 输出 291 = 2070（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT city AS 城市, COUNT(*) AS 客户数 FROM customers GROUP BY city ORDER BY 客户数 DESC LIMIT 5
```
预期结果（5 行）：`[["合肥市", 38], ["深圳市", 38], ["海口市", 37], ["南宁市", 35], ["广州市", 35]]`

**模型生成 SQL**
```sql
SELECT city AS 城市, COUNT(*) AS 客户数量 FROM customers GROUP BY city ORDER BY 客户数量 DESC LIMIT 5
```
实际结果：5 行：`[["合肥市", 38], ["深圳市", 38], ["海口市", 37], ["南宁市", 35], ["广州市", 35]]`

---

## ✅ D03 · 平均订单金额最高的 5 位客户，请给出客户姓名和平均订单金额。

- **维度**：query_type=TopN / aggregation=AVG / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（5 行）
- **耗时**：44.917s（召回 0.002s / 生成 44.901s / 执行 0.014s）｜**token**：输入 1815 + 输出 1784 = 3599（1 次调用）
- **召回**：8 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.customer_name AS 客户, ROUND(AVG(o.total_amount), 2) AS 平均订单金额 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY 平均订单金额 DESC LIMIT 5
```
预期结果（5 行）：`[["侯嘉豪", "7842.74"], ["陶军", "7462.37"], ["韩文博", "4106.94"], ["胡敏", "3686.56"], ["谭伟东", "3558.98"]]`

**模型生成 SQL**
```sql
SELECT c.customer_name AS 客户姓名, AVG(o.total_amount) AS 平均订单金额 FROM customers c JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY 平均订单金额 DESC LIMIT 5
```
实际结果：5 行：`[["侯嘉豪", 7842.735], ["陶军", 7462.367143], ["韩文博", 4106.94], ["胡敏", 3686.56], ["谭伟东", 3558.976667]]`

---

## ✅ D04 · 销量最高的 10 个商品，请给出商品名称和销量（件数）。

- **维度**：query_type=TopN / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（10 行）
- **耗时**：29.182s（召回 0.001s / 生成 29.171s / 执行 0.01s）｜**token**：输入 1672 + 输出 1423 = 3095（1 次调用）
- **召回**：2 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT p.product_name AS 商品, SUM(i.quantity) AS 销量 FROM order_items i JOIN products p ON p.product_id = i.product_id GROUP BY p.product_id, p.product_name ORDER BY 销量 DESC LIMIT 10
```
预期结果（10 行）：`[["稻香 H39 曲奇饼干 500g", "436"], ["润泽 H42 手口湿巾 60抽", "343"], ["伊人 K91 Max 洗衣液 便携装", "260"], ["味珍 M32 手撕肉干 分享装", "237"], ["伊人 T40 Lite 淡香水 正装", "211"], ["麦田 Z52 酱香白酒 礼盒装", "183"], ["花颜 A23 洗衣液 1L", "173"], ["素锦 T16 针织衫 XL码", "169"], ["初本 T95 防晒霜 30ml", "158"], ["果熟 M7 Lite 压榨食用油 5kg", "150"]]`

**模型生成 SQL**
```sql
SELECT product_name AS 商品名称, SUM(quantity) AS 销量_件数 FROM order_items GROUP BY product_name ORDER BY 销量_件数 DESC LIMIT 10
```
实际结果：10 行：`[["稻香 H39 曲奇饼干 500g", 436.0], ["润泽 H42 手口湿巾 60抽", 343.0], ["伊人 K91 Max 洗衣液 便携装", 260.0], ["味珍 M32 手撕肉干 分享装", 237.0], ["伊人 T40 Lite 淡香水 正装", 211.0], ["麦田 Z52 酱香白酒 礼盒装", 183.0], ["花颜 A23 洗衣液 1L", 173.0], ["素锦 T16 针织衫 XL码", 169.0], ["初本 T95 防晒霜 30ml", 158.0], ["果熟 M7 Lite 压榨食用油 5kg", 150.0]]`

---

## ✅ D05 · 订单数量最少的 3 个销售渠道，分别是多少笔订单？

- **维度**：query_type=TopN / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（3 行）
- **耗时**：13.417s（召回 0.002s / 生成 13.41s / 执行 0.005s）｜**token**：输入 1816 + 输出 435 = 2251（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT channel AS 渠道, COUNT(*) AS 订单数 FROM orders GROUP BY channel ORDER BY 订单数 ASC LIMIT 3
```
预期结果（3 行）：`[["品牌官网", 309], ["微信小程序", 637], ["抖音商城", 864]]`

**模型生成 SQL**
```sql
SELECT channel AS 销售渠道, COUNT(*) AS 订单数量 FROM orders GROUP BY channel ORDER BY 订单数量 ASC LIMIT 3
```
实际结果：3 行：`[["品牌官网", 309], ["微信小程序", 637], ["抖音商城", 864]]`

---

## ✅ D06 · 订单金额合计超过 20000 元的客户有哪些？请给出客户姓名和订单金额合计。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=HAVING / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（17 行）
- **耗时**：22.073s（召回 0.002s / 生成 22.056s / 执行 0.015s）｜**token**：输入 1820 + 输出 887 = 2707（1 次调用）
- **召回**：8 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.customer_name AS 客户, ROUND(SUM(o.total_amount), 2) AS 订单金额合计 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name HAVING SUM(o.total_amount) > 20000 ORDER BY 订单金额合计 DESC
```
预期结果（17 行）：`[["彭雪", "53467.31"], ["陶军", "52236.57"], ["钱芳", "42113.06"], ["胡伟东", "39196.19"], ["杨敏", "31710.96"], ["袁艳", "29506.17"], ["苏浩然", "29345.93"], ["冯军", "27403.20"], ["孟伟", "27393.82"], ["何雨欣", "26634.96"], ["魏伟", "24626.50"], ["段鹏", "24443.41"], ["谭晓雯", "24435.37"], ["崔婉婷", "23009.51"], ["黄雪", "22603.99"], ["任刚", "22218.29"], ["蒋娜", "20133.10"]]`

**模型生成 SQL**
```sql
SELECT c.customer_name AS 客户姓名, SUM(o.total_amount) AS 订单金额合计 FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY c.customer_id, c.customer_name HAVING SUM(o.total_amount) > 20000 ORDER BY 订单金额合计 DESC LIMIT 500
```
实际结果：17 行：`[["彭雪", 53467.31], ["陶军", 52236.57], ["钱芳", 42113.06], ["胡伟东", 39196.19], ["杨敏", 31710.96], ["袁艳", 29506.17], ["苏浩然", 29345.93], ["冯军", 27403.2], ["孟伟", 27393.82], ["何雨欣", 26634.96], ["魏伟", 24626.5], ["段鹏", 24443.41], ["谭晓雯", 24435.37], ["崔婉婷", 23009.51], ["黄雪", 22603.99], ["任刚", 22218.29], ["蒋娜", 20133.1]]`

---

## ✅ E01 · 状态为已完成的订单，其订单金额合计占全部订单金额的百分之多少？请用百分数表示并保留两位小数。

- **维度**：query_type=占比计算 / aggregation=条件聚合 / join=单表 / filter=条件表达式 / time=无 / group_order=无分组
- **判定**：结果正确 —— 结果集一致（1 行）
- **耗时**：19.942s（召回 0.002s / 生成 19.933s / 执行 0.007s）｜**token**：输入 1836 + 输出 845 = 2681（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT ROUND(SUM(CASE WHEN order_status = '已完成' THEN total_amount ELSE 0 END) * 100.0 / SUM(total_amount), 2) AS 占比 FROM orders
```
预期结果（1 行）：`[["86.22"]]`

**模型生成 SQL**
```sql
SELECT ROUND(SUM(CASE WHEN order_status = '已完成' THEN COALESCE(total_amount, 0) ELSE 0 END) / NULLIF(SUM(COALESCE(total_amount, 0)), 0) * 100, 2) AS 已完成订单金额占比 FROM orders LIMIT 500
```
实际结果：1 行：`[[86.22]]`

---

## ✅ E02 · 每个月的订单数量和订单金额合计分别是多少？请按月份从早到晚排列，月份格式为 YYYY-MM。

- **维度**：query_type=时间序列 / aggregation=多聚合 / join=单表 / filter=无 / time=按月 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（22 行）
- **耗时**：11.777s（召回 0.001s / 生成 11.767s / 执行 0.008s）｜**token**：输入 1807 + 输出 606 = 2413（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT DATE_FORMAT(order_time, '%Y-%m') AS 月份, COUNT(*) AS 订单数, ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders GROUP BY 月份 ORDER BY 月份
```
预期结果（22 行）：`[["2025-01", 197, "80939.36"], ["2025-02", 130, "55398.92"], ["2025-03", 166, "55550.55"], ["2025-04", 182, "126926.47"], ["2025-05", 225, "92099.90"], ["2025-06", 263, "152960.01"], ["2025-07", 183, "84996.23"], ["2025-08", 208, "86233.92"], ["2025-09", 220, "112526.40"], ["2025-10", 257, "86783.58"], ["2025-11", 343, "131718.56"], ["2025-12", 316, "146294.92"], ["2026-01", 277, "156361.69"], ["2`

**模型生成 SQL**
```sql
SELECT DATE_FORMAT(order_date, '%Y-%m') AS 月份, COUNT(*) AS 订单数量, SUM(total_amount) AS 订单金额合计 FROM orders GROUP BY DATE_FORMAT(order_date, '%Y-%m') ORDER BY 月份 ASC LIMIT 500
```
实际结果：22 行：`[["2025-01", 197, 80939.36], ["2025-02", 130, 55398.92], ["2025-03", 166, 55550.55], ["2025-04", 182, 126926.47], ["2025-05", 225, 92099.9], ["2025-06", 263, 152960.01], ["2025-07", 183, 84996.23], ["2025-08", 208, 86233.92], ["2025-09", 220, 112526.4], ["2025-10", 257, 86783.58], ["2025-11", 343, 131718.56], ["2025-12", 316, 146294.92], ["2026-01", 277, 156361.69], ["2026-02", 144, 75287.57], ["2`

---

## ✅ E03 · 订单金额高于全部订单平均订单金额的订单一共有多少笔？

- **维度**：query_type=计数 / aggregation=COUNT / join=单表 / filter=标量子查询 / time=无 / group_order=无分组
- **判定**：结果正确 —— 结果集一致（1 行）
- **耗时**：9.206s（召回 0.001s / 生成 9.199s / 执行 0.006s）｜**token**：输入 1810 + 输出 440 = 2250（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT COUNT(*) AS 订单数 FROM orders WHERE total_amount > (SELECT AVG(total_amount) FROM orders)
```
预期结果（1 行）：`[[940]]`

**模型生成 SQL**
```sql
SELECT COUNT(*) AS order_count FROM orders WHERE total_amount > (SELECT AVG(total_amount) FROM orders) LIMIT 500
```
实际结果：1 行：`[[940]]`

---

## ✅ E04 · 标价高于其所属二级分类平均标价的商品有多少个？

- **维度**：query_type=计数 / aggregation=COUNT / join=单表 / filter=相关子查询 / time=无 / group_order=无分组
- **判定**：结果正确 —— 结果集一致（1 行）
- **耗时**：87.596s（召回 0.001s / 生成 87.581s / 执行 0.014s）｜**token**：输入 1630 + 输出 4550 = 6180（1 次调用）
- **召回**：0 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT COUNT(*) AS 商品数 FROM products p WHERE p.price > (SELECT AVG(p2.price) FROM products p2 WHERE p2.category_id = p.category_id)
```
预期结果（1 行）：`[[110]]`

**模型生成 SQL**
```sql
SELECT COUNT(*) AS 商品数量
FROM products p
JOIN categories c ON p.category_id = c.category_id
JOIN (
    SELECT
        CASE
            WHEN c2.level = 2 THEN c2.category_id
            WHEN c2.level = 3 THEN c2.parent_id
        END AS level2_category_id,
        AVG(p2.price) AS avg_price
    FROM products p2
    JOIN categories c2 ON p2.category_id = c2.category_id
    WHERE c2.level IN (2, 3)
    GROUP BY
        CASE
            WHEN c2.level = 2 THEN c2.category_id
            WHEN c2.level = 3 THEN c2.parent_id
        END
) cat_avg
ON CASE
    WHEN c.level = 2 THEN c.category_id
    WHEN c.level = 3 THEN c.parent_id
END = cat_avg.level2_category_id
WHERE p.price > cat_avg.avg_price
LIMIT 500
```
实际结果：1 行：`[[110]]`

---

## ✅ E05 · 各销售渠道的订单金额，分别占全站订单金额的百分之多少？请用百分数表示并保留两位小数。

- **维度**：query_type=占比计算 / aggregation=SUM / join=单表 / filter=标量子查询 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：28.493s（召回 0.001s / 生成 28.481s / 执行 0.01s）｜**token**：输入 1835 + 输出 1396 = 3231（1 次调用）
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
  ROUND(COALESCE(SUM(o.total_amount), 0) * 100.0 / NULLIF((SELECT SUM(total_amount) FROM orders), 0), 2) AS 订单金额占比_百分比
FROM orders o
GROUP BY o.channel
ORDER BY 订单金额占比_百分比 DESC
LIMIT 500
```
实际结果：6 行：`[["京东", 23.48], ["天猫", 22.3], ["线下门店", 19.51], ["抖音商城", 16.79], ["微信小程序", 12.47], ["品牌官网", 5.46]]`

---

## ❌ E06 · 各会员等级客户的人均订单数是多少？请按人均订单数降序排列，保留两位小数。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('青铜会员', 4.2)，实际 ('青铜会员', 2.96)
- **耗时**：37.149s（召回 0.001s / 生成 37.141s / 执行 0.007s）｜**token**：输入 1695 + 输出 1416 = 3111（1 次调用）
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
- **判定**：结果不符 —— 行内容不同：预期 ('图书', 1.9)，实际 ('图书', 0.0)
- **耗时**：96.779s（召回 0.001s / 生成 96.768s / 执行 0.01s）｜**token**：输入 1648 + 输出 3937 = 5585（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal) * 100.0 / (SELECT SUM(subtotal) FROM order_items), 2) AS 占比 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 占比 DESC
```
预期结果（10 行）：`[["数码", "45.04"], ["家电", "14.05"], ["服饰", "9.21"], ["美妆", "7.12"], ["食品", "6.72"], ["母婴", "5.24"], ["酒水", "3.69"], ["家居", "3.68"], ["运动", "3.37"], ["图书", "1.90"]]`

**模型生成 SQL**
```sql
SELECT c.name AS 一级分类, COALESCE(ROUND(COALESCE(SUM(oi.subtotal), 0) * 100.0 / NULLIF((SELECT SUM(oi2.subtotal) FROM order_items oi2), 0), 2), 0.00) AS 销售额占比 FROM categories c LEFT JOIN products p ON p.category_id = c.category_id LEFT JOIN order_items oi ON oi.product_id = p.product_id WHERE c.level = 1 GROUP BY c.category_id, c.name ORDER BY 销售额占比 DESC LIMIT 500
```
实际结果：10 行：`[["家电", 0.0], ["数码", 0.0], ["食品", 0.0], ["服饰", 0.0], ["美妆", 0.0], ["母婴", 0.0], ["运动", 0.0], ["家居", 0.0], ["图书", 0.0], ["酒水", 0.0]]`

---

## 💥 E08 · 每个季度的订单数量和订单金额合计分别是多少？请按季度从早到晚排列，季度格式为 2026Q1。

- **维度**：query_type=时间序列 / aggregation=多聚合 / join=单表 / filter=无 / time=按季度 / group_order=分组+排序
- **判定**：执行失败 —— SQL 执行错误：(1055, "Expression #1 of SELECT list is not in GROUP BY clause and contains nonaggregated column 'business_v2.orders.order_date' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")
- **耗时**：28.335s（召回 0.002s / 生成 28.322s / 执行 0.007s）｜**token**：输入 1812 + 输出 1246 = 3058（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT CONCAT(YEAR(order_time), 'Q', QUARTER(order_time)) AS 季度, COUNT(*) AS 订单数, ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders GROUP BY 季度 ORDER BY 季度
```
预期结果（8 行）：`[["2025Q1", 493, "191888.83"], ["2025Q2", 670, "371986.38"], ["2025Q3", 611, "283756.55"], ["2025Q4", 916, "364797.06"], ["2026Q1", 633, "377196.81"], ["2026Q2", 860, "332309.65"], ["2026Q3", 764, "381174.21"], ["2026Q4", 53, "33841.98"]]`

**模型生成 SQL**
```sql
SELECT CONCAT(YEAR(order_date), 'Q', QUARTER(order_date)) AS 季度, COUNT(*) AS 订单数量, SUM(total_amount) AS 订单金额合计 FROM orders GROUP BY YEAR(order_date), QUARTER(order_date) ORDER BY YEAR(order_date), QUARTER(order_date) LIMIT 500
```
实际结果：0 行：`[]`
执行错误：`SQL 执行错误：(1055, "Expression #1 of SELECT list is not in GROUP BY clause and contains nonaggregated column 'business_v2.orders.order_date' which is not functionally dependent on columns in GROUP BY clause; this is incompatible with sql_mode=only_full_group_by")`

---
