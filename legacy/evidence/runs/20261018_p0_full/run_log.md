# bi-nl2sql 准确性评测 · 逐题运行日志

- 生成时间：2026-10-18 13:57:28
- 题目总数：34
- 整体准确率：**58.82%**

## ✅ A01 · 各订单状态下的商品购买件数分别是多少？请按件数从高到低排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：22.594s（召回 0.002s / 生成 22.551s / 执行 0.04s）｜**token**：输入 2347 + 输出 920 = 3267（1 次调用）
- **召回**：1 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.order_status AS 订单状态, SUM(i.quantity) AS 购买件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id GROUP BY o.order_status ORDER BY 购买件数 DESC
```
预期结果（6 行）：`[["已完成", "10075"], ["已取消", "704"], ["已退款", "689"], ["已发货", "183"], ["待付款", "25"], ["已付款", "24"]]`

**模型生成 SQL**
```sql
SELECT order_status AS 订单状态, COALESCE(SUM(item_count), 0) AS 商品购买件数 FROM orders GROUP BY order_status ORDER BY 商品购买件数 DESC LIMIT 100
```
实际结果：6 行：`[["已完成", 10075.0], ["已取消", 704.0], ["已退款", 689.0], ["已发货", 183.0], ["待付款", 25.0], ["已付款", 24.0]]`

---

## ✅ A02 · 每个商品品类（二级分类）的销量（件数）分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：53.922s（召回 0.002s / 生成 53.898s / 执行 0.021s）｜**token**：输入 2322 + 输出 2165 = 4487（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, SUM(i.quantity) AS 销量 FROM order_items i JOIN categories c ON c.category_id = i.category_id GROUP BY c.name
```
预期结果（41 行）：`[["洗护清洁", "645"], ["健身器材", "111"], ["鞋靴", "325"], ["影音娱乐", "190"], ["智能穿戴", "159"], ["生鲜果蔬", "341"], ["面部护理", "505"], ["女装", "577"], ["纸品湿巾", "740"], ["数码配件", "409"], ["个护健康", "249"], ["休闲零食", "1081"], ["白酒", "106"], ["球类运动", "180"], ["葡萄酒", "190"], ["手机通讯", "197"], ["运动服饰", "241"], ["粮油调味", "466"], ["酒水饮料", "454"], ["童装童鞋", "300"], ["小说文学", "364"], ["厨具餐具", "346"], ["饮料冲调", "299"], ["玩具乐器", "178"`

**模型生成 SQL**
```sql
SELECT c.name AS category_name, SUM(oi.quantity) AS total_quantity FROM order_items oi JOIN categories c ON oi.category_id = c.category_id WHERE c.level = 2 GROUP BY c.category_id, c.name ORDER BY total_quantity DESC LIMIT 100
```
实际结果：41 行：`[["休闲零食", 1081.0], ["纸品湿巾", 740.0], ["洗护清洁", 645.0], ["女装", 577.0], ["面部护理", 505.0], ["彩妆香水", 479.0], ["粮油调味", 466.0], ["酒水饮料", 454.0], ["数码配件", 409.0], ["小说文学", 364.0], ["厨具餐具", 346.0], ["生鲜果蔬", 341.0], ["鞋靴", 325.0], ["男装", 308.0], ["童装童鞋", 300.0], ["饮料冲调", 299.0], ["儿童读物", 289.0], ["个护健康", 249.0], ["教辅考试", 243.0], ["运动服饰", 241.0], ["家纺", 241.0], ["手机通讯", 197.0], ["影音娱乐", 190.0], ["葡萄酒", 190.0],`

---

## ✅ A03 · 各会员等级客户一共下了多少笔订单？请按订单数降序排列。

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（4 行）
- **耗时**：15.956s（召回 0.003s / 生成 15.943s / 执行 0.01s）｜**token**：输入 2378 + 输出 770 = 3148（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(*) AS 订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 订单数 DESC
```
预期结果（4 行）：`[["青铜会员", 2619], ["白银会员", 1754], ["黄金会员", 512], ["铂金会员", 115]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(o.order_id) AS 订单数
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
GROUP BY c.member_level_name
ORDER BY 订单数 DESC
LIMIT 100
```
实际结果：4 行：`[["青铜会员", 2619], ["白银会员", 1754], ["黄金会员", 512], ["铂金会员", 115]]`

---

## ✅ A04 · 各销售渠道的订单数和购买件数分别是多少？请按订单数降序排列。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：17.446s（召回 0.002s / 生成 17.435s / 执行 0.008s）｜**token**：输入 2421 + 输出 761 = 3182（1 次调用）
- **召回**：4 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, COUNT(DISTINCT o.order_id) AS 订单数, SUM(i.quantity) AS 购买件数 FROM orders o JOIN order_items i ON i.order_id = o.order_id GROUP BY o.channel ORDER BY 订单数 DESC
```
预期结果（6 行）：`[["京东", 1194, "2720"], ["天猫", 1121, "2524"], ["线下门店", 875, "2019"], ["抖音商城", 864, "2097"], ["微信小程序", 637, "1554"], ["品牌官网", 309, "786"]]`

**模型生成 SQL**
```sql
SELECT o.channel AS sales_channel, COUNT(o.order_id) AS order_count, COALESCE(SUM(o.item_count), 0) AS item_count FROM orders o GROUP BY o.channel ORDER BY order_count DESC LIMIT 100
```
实际结果：6 行：`[["京东", 1194, 2720.0], ["天猫", 1121, 2524.0], ["线下门店", 875, 2019.0], ["抖音商城", 864, 2097.0], ["微信小程序", 637, 1554.0], ["品牌官网", 309, 786.0]]`

---

## ✅ A05 · 各销售渠道的支付金额合计是多少元？请按金额降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：10.665s（召回 0.002s / 生成 10.655s / 执行 0.007s）｜**token**：输入 2520 + 输出 520 = 3040（1 次调用）
- **召回**：8 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, ROUND(SUM(p.amount), 2) AS 支付金额合计 FROM orders o JOIN payments p ON p.order_id = o.order_id GROUP BY o.channel ORDER BY 支付金额合计 DESC
```
预期结果（6 行）：`[["京东", "520978.94"], ["天猫", "484124.57"], ["线下门店", "432775.54"], ["抖音商城", "378773.89"], ["微信小程序", "274976.40"], ["品牌官网", "121193.47"]]`

**模型生成 SQL**
```sql
SELECT o.channel AS sales_channel, COALESCE(SUM(o.paid_amount), 0) AS total_paid_amount FROM orders o GROUP BY o.channel ORDER BY total_paid_amount DESC LIMIT 100
```
实际结果：6 行：`[["京东", 520978.94], ["天猫", 484124.57], ["线下门店", 432775.54], ["抖音商城", 378773.89], ["微信小程序", 274976.4], ["品牌官网", 121193.47]]`

---

## ✅ A06 · 下单数量最多的 15 位客户，请给出客户姓名和订单数。

- **维度**：query_type=TopN / aggregation=COUNT / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（15 行）
- **耗时**：14.164s（召回 0.002s / 生成 14.159s / 执行 0.003s）｜**token**：输入 2461 + 输出 484 = 2945（1 次调用）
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

## ❌ B01 · 每个区域的商品销售额分别是多少元？请按销售额从高到低排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('东北', 221234.36)，实际 ('东北', 202496.01)
- **耗时**：44.347s（召回 0.002s / 生成 44.326s / 执行 0.019s）｜**token**：输入 2403 + 输出 2035 = 4438（1 次调用）
- **召回**：3 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.region ORDER BY 销售额 DESC
```
预期结果（7 行）：`[["华东", "785168.16"], ["华南", "442742.81"], ["华北", "358973.72"], ["华中", "319695.14"], ["东北", "221234.36"], ["西南", "133594.24"], ["西北", "68289.74"]]`

**模型生成 SQL**
```sql
SELECT region AS 销售区域, SUM(goods_amount) AS 商品销售额 FROM orders WHERE order_status IN ('已付款', '已发货', '已完成') GROUP BY region ORDER BY 商品销售额 DESC LIMIT 100
```
实际结果：7 行：`[["华东", 695186.16], ["华南", 402255.07], ["华北", 322288.48], ["华中", 277340.22], ["东北", 202496.01], ["西南", 119307.66], ["西北", 63133.04]]`

---

## ❌ B02 · 每个二级商品分类涉及多少个订单（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=三表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果不符 —— 行内容不同：预期 ('个护健康', 164.0)，实际 (10.0, '智能穿戴', 95.0)
- **耗时**：19.051s（召回 0.002s / 生成 19.029s / 执行 0.019s）｜**token**：输入 2349 + 输出 907 = 3256（1 次调用）
- **召回**：2 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(DISTINCT o.order_id) AS 订单数 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN orders o ON o.order_id = i.order_id GROUP BY c.name
```
预期结果（41 行）：`[["个护健康", 164], ["休闲零食", 700], ["健身器材", 70], ["儿童读物", 177], ["厨具餐具", 198], ["厨房电器", 118], ["啤酒洋酒", 119], ["大家电", 45], ["女装", 378], ["奶粉辅食", 122], ["家具", 17], ["家纺", 171], ["家装建材", 41], ["小说文学", 218], ["彩妆香水", 281], ["影音娱乐", 116], ["户外装备", 66], ["手机通讯", 111], ["教辅考试", 155], ["数码配件", 270], ["文娱乐器", 64], ["智能穿戴", 95], ["洗护清洁", 429], ["玩具乐器", 124], ["球类运动", 122], ["生活电器", 116], ["生鲜果蔬", 224], ["电脑办公",`

**模型生成 SQL**
```sql
SELECT c.category_id AS 二级分类ID, c.name AS 二级分类名称, COUNT(DISTINCT oi.order_id) AS 订单数
FROM order_items oi
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
GROUP BY c.category_id, c.name
ORDER BY 订单数 DESC
LIMIT 1000
```
实际结果：41 行：`[[13, "休闲零食", 700], [26, "纸品湿巾", 489], [25, "洗护清洁", 429], [18, "女装", 378], [23, "面部护理", 313], [14, "粮油调味", 299], [24, "彩妆香水", 281], [16, "酒水饮料", 278], [11, "数码配件", 270], [15, "生鲜果蔬", 224], [20, "鞋靴", 223], [43, "小说文学", 218], [51, "饮料冲调", 208], [19, "男装", 201], [40, "厨具餐具", 198], [31, "童装童鞋", 195], [45, "儿童读物", 177], [38, "家纺", 171], [5, "个护健康", 164], [33, "运动服饰", 159], [44, "教辅考试", 155], [30, "玩具乐`

---

## ❌ B03 · 各会员等级客户的购买件数分别是多少？请按件数降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', 4313.0)，实际 ('白银会员', 3876.0)
- **耗时**：133.471s（召回 0.002s / 生成 133.434s / 执行 0.035s）｜**token**：输入 2332 + 输出 5397 = 7729（1 次调用）
- **召回**：1 条知识
- **表召回**：需 3 张、覆盖 3 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, SUM(i.quantity) AS 购买件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 购买件数 DESC
```
预期结果（4 行）：`[["青铜会员", "5820"], ["白银会员", "4313"], ["黄金会员", "1269"], ["铂金会员", "298"]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COALESCE(SUM(oi.quantity), 0) AS 购买件数 FROM customers c LEFT JOIN orders o ON c.customer_id = o.customer_id AND o.order_status IN ('已付款', '已发货', '已完成') LEFT JOIN order_items oi ON o.order_id = oi.order_id GROUP BY c.member_level, c.member_level_name ORDER BY 购买件数 DESC LIMIT 100
```
实际结果：4 行：`[["青铜会员", 5019.0], ["白银会员", 3876.0], ["黄金会员", 1123.0], ["铂金会员", 264.0]]`

---

## ❌ B04 · 各销售渠道下每个二级分类的销售额分别是多少？请按渠道和销售额排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=三表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('京东', '个护健康', 5155.33)，实际 ('京东', '个护健康', 5036.97)
- **耗时**：51.673s（召回 0.002s / 生成 51.629s / 执行 0.042s）｜**token**：输入 2374 + 输出 1985 = 4359（1 次调用）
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
  AND o.order_status IN ('已付款', '已发货', '已完成')
GROUP BY o.channel, c.category_id, c.name
ORDER BY 销售渠道 ASC, 销售额 DESC
LIMIT 1000
```
实际结果：246 行：`[["京东", "手机通讯", 133915.35], ["京东", "电脑办公", 52424.23], ["京东", "大家电", 35941.9], ["京东", "厨房电器", 26822.48], ["京东", "女装", 21097.28], ["京东", "休闲零食", 15335.57], ["京东", "面部护理", 14679.06], ["京东", "智能穿戴", 13448.35], ["京东", "生活电器", 13250.03], ["京东", "影音娱乐", 12568.48], ["京东", "家纺", 11388.07], ["京东", "鞋靴", 9900.09], ["京东", "奶粉辅食", 9603.8], ["京东", "男装", 8996.28], ["京东", "酒水饮料", 8259.17], ["京东", "玩具乐器", 6839.92]`

---

## ❌ B05 · 每个区域各二级分类的购买件数分别是多少？

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果不符 —— 行数不同：预期 286 行，实际 285 行
- **耗时**：57.393s（召回 0.002s / 生成 57.354s / 执行 0.036s）｜**token**：输入 2401 + 输出 1926 = 4327（1 次调用）
- **召回**：3 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.region AS 区域, cat.name AS 二级分类, SUM(i.quantity) AS 件数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN categories cat ON cat.category_id = i.category_id GROUP BY c.region, cat.name
```
预期结果（286 行）：`[["华中", "教辅考试", "42"], ["华中", "彩妆香水", "67"], ["华中", "电脑办公", "11"], ["华中", "葡萄酒", "43"], ["华中", "女装", "92"], ["华中", "洗护清洁", "103"], ["华中", "休闲零食", "126"], ["华中", "男装", "35"], ["华中", "面部护理", "72"], ["华中", "健身器材", "31"], ["华中", "智能穿戴", "14"], ["华中", "运动服饰", "43"], ["华中", "奶粉辅食", "19"], ["华中", "小说文学", "53"], ["华中", "鞋靴", "53"], ["华中", "酒水饮料", "72"], ["华中", "数码配件", "66"], ["华中", "白酒", "27"], ["华中", "纸品`

**模型生成 SQL**
```sql
SELECT o.region AS 区域, c.name AS 二级分类, SUM(oi.quantity) AS 购买件数 FROM orders o JOIN order_items oi ON oi.order_id = o.order_id JOIN categories c ON c.category_id = oi.category_id AND c.level = 2 WHERE o.order_status IN ('已付款', '已发货', '已完成') GROUP BY o.region, c.name ORDER BY o.region, SUM(oi.quantity) DESC LIMIT 1000
```
实际结果：285 行：`[["东北", "休闲零食", 103.0], ["东北", "洗护清洁", 57.0], ["东北", "纸品湿巾", 51.0], ["东北", "粮油调味", 41.0], ["东北", "面部护理", 39.0], ["东北", "小说文学", 38.0], ["东北", "彩妆香水", 38.0], ["东北", "童装童鞋", 37.0], ["东北", "厨具餐具", 37.0], ["东北", "女装", 35.0], ["东北", "生鲜果蔬", 34.0], ["东北", "个护健康", 29.0], ["东北", "葡萄酒", 26.0], ["东北", "数码配件", 23.0], ["东北", "男装", 22.0], ["东北", "家纺", 21.0], ["东北", "影音娱乐", 21.0], ["东北", "鞋靴", 20.0], ["东北", "酒水饮`

---

## ❌ B06 · 各会员等级客户购买的商品一共涉及多少个不同品牌（去重统计）？

- **维度**：query_type=聚合统计 / aggregation=COUNT_DISTINCT / join=四表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果不符 —— 行内容不同：预期 ('铂金会员', 46.0)，实际 ('铂金会员', 45.0)
- **耗时**：91.91s（召回 0.003s / 生成 91.86s / 执行 0.048s）｜**token**：输入 2332 + 输出 4255 = 6587（1 次调用）
- **召回**：1 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT p.brand_id) AS 品牌数 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = i.product_id GROUP BY c.member_level_name
```
预期结果（4 行）：`[["白银会员", 50], ["铂金会员", 46], ["青铜会员", 50], ["黄金会员", 50]]`

**模型生成 SQL**
```sql
SELECT c.member_level_name AS 会员等级, COUNT(DISTINCT b.brand_id) AS 不同品牌数
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.customer_id AND o.order_status IN ('已付款', '已发货', '已完成')
LEFT JOIN order_items oi ON oi.order_id = o.order_id
LEFT JOIN products p ON p.product_id = oi.product_id
LEFT JOIN brands b ON b.brand_id = p.brand_id
GROUP BY c.member_level, c.member_level_name
ORDER BY c.member_level
LIMIT 100
```
实际结果：4 行：`[["青铜会员", 50], ["白银会员", 50], ["黄金会员", 50], ["铂金会员", 45]]`

---

## ❌ B07 · 各个一级商品分类的销售额分别是多少元？请按销售额从高到低排列（分类表是两级的，注意一级与二级的关系）。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=自关联 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('图书', 44311.18)，实际 ('图书', 38913.42)
- **耗时**：41.351s（召回 0.002s / 生成 41.313s / 执行 0.036s）｜**token**：输入 2335 + 输出 1733 = 4068（1 次调用）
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
  c1.name AS 一级分类,
  SUM(oi.subtotal) AS 销售额
FROM order_items oi
JOIN orders o
  ON oi.order_id = o.order_id
JOIN categories c2
  ON oi.category_id = c2.category_id
JOIN categories c1
  ON c2.parent_id = c1.category_id
WHERE
  o.order_status IN ('已付款', '已发货', '已完成')
  AND c1.level = 1
  AND c2.level = 2
GROUP BY
  c1.category_id,
  c1.name
ORDER BY
  销售额 DESC
LIMIT 100
```
实际结果：10 行：`[["数码", 950845.91], ["家电", 297797.32], ["服饰", 191284.79], ["食品", 140121.11], ["美妆", 138991.56], ["母婴", 107233.15], ["家居", 76915.9], ["酒水", 73499.18], ["运动", 66404.3], ["图书", 38913.42]]`

---

## ❌ B08 · 各渠道下每个品牌的商品销售额分别是多少元？请按销售额降序排列。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=四表 / filter=无 / time=无 / group_order=多维分组+排序
- **判定**：结果不符 —— 行数不同：预期 299 行，实际 297 行
- **耗时**：45.699s（召回 0.002s / 生成 45.658s / 执行 0.039s）｜**token**：输入 2374 + 输出 1863 = 4237（1 次调用）
- **召回**：2 条知识
- **表召回**：需 4 张、覆盖 4 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT o.channel AS 渠道, b.name AS 品牌, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN orders o ON o.order_id = i.order_id JOIN products p ON p.product_id = i.product_id JOIN brands b ON b.brand_id = p.brand_id GROUP BY o.channel, b.name ORDER BY 销售额 DESC
```
预期结果（299 行）：`[["京东", "星辰", "119340.26"], ["天猫", "启元", "84913.30"], ["线下门店", "格物", "71330.13"], ["抖音商城", "启元", "61049.56"], ["线下门店", "启元", "60142.22"], ["天猫", "格物", "56679.58"], ["线下门店", "云川", "54177.37"], ["京东", "清风", "53498.43"], ["天猫", "云川", "49267.95"], ["京东", "格物", "45029.99"], ["京东", "睿科", "44556.88"], ["天猫", "星辰", "41624.69"], ["微信小程序", "启元", "40410.79"], ["线下门店", "清风", "38514.58"], ["天猫", "清风", "36283.6`

**模型生成 SQL**
```sql
SELECT o.channel AS 销售渠道, b.name AS 品牌, COALESCE(SUM(oi.subtotal), 0) AS 商品销售额 FROM order_items oi JOIN orders o ON oi.order_id = o.order_id JOIN products p ON oi.product_id = p.product_id JOIN brands b ON p.brand_id = b.brand_id WHERE o.order_status IN ('已付款', '已发货', '已完成') GROUP BY o.channel, b.brand_id, b.name ORDER BY 商品销售额 DESC LIMIT 1000
```
实际结果：297 行：`[["京东", "星辰", 118762.03], ["天猫", "启元", 77990.35], ["线下门店", "格物", 63968.15], ["天猫", "格物", 55401.92], ["线下门店", "云川", 54177.37], ["京东", "清风", 52398.71], ["抖音商城", "启元", 49639.23], ["线下门店", "启元", 47895.94], ["天猫", "云川", 43298.31], ["天猫", "星辰", 41597.0], ["微信小程序", "启元", 40410.79], ["线下门店", "清风", 38514.58], ["京东", "睿科", 35591.42], ["抖音商城", "睿科", 29802.59], ["京东", "格物", 29801.91], ["微信小程序", "格物", 29526.49`

---

## ✅ C01 · 按订单状态和销售渠道两个维度统计，各有多少笔订单？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果正确 —— 结果集一致（33 行）
- **耗时**：11.519s（召回 0.002s / 生成 11.506s / 执行 0.011s）｜**token**：输入 2456 + 输出 497 = 2953（1 次调用）
- **召回**：5 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT order_status AS 订单状态, channel AS 渠道, COUNT(*) AS 订单数 FROM orders GROUP BY order_status, channel
```
预期结果（33 行）：`[["已完成", "线下门店", 745], ["已完成", "微信小程序", 554], ["已完成", "京东", 1031], ["已完成", "抖音商城", 737], ["已取消", "微信小程序", 34], ["已退款", "品牌官网", 18], ["已完成", "天猫", 954], ["已退款", "线下门店", 51], ["已取消", "线下门店", 48], ["已退款", "京东", 67], ["已退款", "抖音商城", 64], ["已完成", "品牌官网", 273], ["已取消", "天猫", 65], ["已取消", "京东", 72], ["已退款", "微信小程序", 32], ["已退款", "天猫", 79], ["已取消", "抖音商城", 47], ["已取消", "品牌官网", 15], ["已发货", "微信小程序", 15], [`

**模型生成 SQL**
```sql
SELECT order_status AS 订单状态, channel AS 销售渠道, COUNT(*) AS 订单数 FROM orders GROUP BY order_status, channel ORDER BY 订单数 DESC LIMIT 100
```
实际结果：33 行：`[["已完成", "京东", 1031], ["已完成", "天猫", 954], ["已完成", "线下门店", 745], ["已完成", "抖音商城", 737], ["已完成", "微信小程序", 554], ["已完成", "品牌官网", 273], ["已退款", "天猫", 79], ["已取消", "京东", 72], ["已退款", "京东", 67], ["已取消", "天猫", 65], ["已退款", "抖音商城", 64], ["已退款", "线下门店", 51], ["已取消", "线下门店", 48], ["已取消", "抖音商城", 47], ["已取消", "微信小程序", 34], ["已退款", "微信小程序", 32], ["已发货", "线下门店", 28], ["已发货", "京东", 21], ["已退款", "品牌官网", 18], ["已发`

---

## ✅ C02 · 各订单状态分别有多少笔订单、订单金额合计是多少元？

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=单表 / filter=无 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（6 行）
- **耗时**：16.397s（召回 0.004s / 生成 16.382s / 执行 0.011s）｜**token**：输入 2512 + 输出 544 = 3056（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT order_status AS 订单状态, COUNT(*) AS 订单数, ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders GROUP BY order_status
```
预期结果（6 行）：`[["已付款", 12, "9990.96"], ["已发货", 93, "63765.39"], ["已取消", 281, "117711.74"], ["已完成", 4294, "2014947.62"], ["已退款", 311, "124118.84"], ["待付款", 9, "6416.92"]]`

**模型生成 SQL**
```sql
SELECT order_status AS 订单状态, COUNT(*) AS 订单数, COALESCE(SUM(total_amount), 0) AS 订单金额合计 FROM orders GROUP BY order_status ORDER BY 订单金额合计 DESC LIMIT 100
```
实际结果：6 行：`[["已完成", 4294, 2014947.62], ["已退款", 311, 124118.84], ["已取消", 281, 117711.74], ["已发货", 93, 63765.39], ["已付款", 12, 9990.96], ["待付款", 9, 6416.92]]`

---

## ✅ C03 · 每年新注册的客户有多少人？请按年份从早到晚排列。

- **维度**：query_type=时间序列 / aggregation=COUNT / join=单表 / filter=无 / time=按年 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（3 行）
- **耗时**：12.125s（召回 0.002s / 生成 12.119s / 执行 0.004s）｜**token**：输入 2319 + 输出 585 = 2904（1 次调用）
- **召回**：0 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT YEAR(register_at) AS 年份, COUNT(*) AS 客户数 FROM customers GROUP BY 年份 ORDER BY 年份
```
预期结果（3 行）：`[[2024, 244], [2025, 396], [2026, 360]]`

**模型生成 SQL**
```sql
SELECT YEAR(register_at) AS registration_year, COUNT(*) AS customer_count FROM customers WHERE register_at IS NOT NULL GROUP BY YEAR(register_at) ORDER BY registration_year ASC LIMIT 100
```
实际结果：3 行：`[[2024, 244], [2025, 396], [2026, 360]]`

---

## ✅ C04 · 商品分为在售和已下架两组，各有多少个商品？请分别用“在售”“已下架”标注。

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=条件表达式 / time=无 / group_order=单维分组
- **判定**：结果正确 —— 结果集一致（2 行）
- **耗时**：19.32s（召回 0.003s / 生成 19.31s / 执行 0.007s）｜**token**：输入 2331 + 输出 647 = 2978（1 次调用）
- **召回**：0 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END AS 状态, COUNT(*) AS 商品数 FROM products GROUP BY 状态
```
预期结果（2 行）：`[["已下架", 7], ["在售", 293]]`

**模型生成 SQL**
```sql
SELECT CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END AS 商品状态, COUNT(*) AS 商品数量 FROM products GROUP BY CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END ORDER BY 商品数量 DESC LIMIT 100
```
实际结果：2 行：`[["在售", 293], ["已下架", 7]]`

---

## ❌ C05 · 每个会员等级在各区域分别有多少位客户？

- **维度**：query_type=聚合统计 / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=多维分组
- **判定**：结果不符 —— 行内容不同：预期 ('白银会员', '东北', 11.0)，实际 (1.0, '青铜会员', '东北', 79.0)
- **耗时**：14.621s（召回 0.002s / 生成 14.614s / 执行 0.005s）｜**token**：输入 2424 + 输出 528 = 2952（1 次调用）
- **召回**：4 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT member_level_name AS 会员等级, region AS 区域, COUNT(*) AS 客户数 FROM customers GROUP BY member_level_name, region
```
预期结果（21 行）：`[["铂金会员", "华中", 1], ["白银会员", "西北", 7], ["黄金会员", "华东", 5], ["白银会员", "华北", 16], ["白银会员", "华南", 17], ["黄金会员", "华南", 3], ["白银会员", "华东", 32], ["白银会员", "华中", 12], ["黄金会员", "华中", 1], ["青铜会员", "华北", 166], ["青铜会员", "华东", 266], ["白银会员", "东北", 11], ["青铜会员", "华南", 185], ["青铜会员", "华中", 91], ["白银会员", "西南", 5], ["青铜会员", "西南", 68], ["青铜会员", "东北", 79], ["黄金会员", "华北", 2], ["黄金会员", "东北", 2], ["青铜会员", "西北", 30], ["铂金`

**模型生成 SQL**
```sql
SELECT member_level, member_level_name, region, COUNT(customer_id) AS customer_count FROM customers GROUP BY member_level, member_level_name, region ORDER BY member_level, region LIMIT 100
```
实际结果：21 行：`[[1, "青铜会员", "东北", 79], [1, "青铜会员", "华东", 266], [1, "青铜会员", "华中", 91], [1, "青铜会员", "华北", 166], [1, "青铜会员", "华南", 185], [1, "青铜会员", "西北", 30], [1, "青铜会员", "西南", 68], [2, "白银会员", "东北", 11], [2, "白银会员", "华东", 32], [2, "白银会员", "华中", 12], [2, "白银会员", "华北", 16], [2, "白银会员", "华南", 17], [2, "白银会员", "西北", 7], [2, "白银会员", "西南", 5], [3, "黄金会员", "东北", 2], [3, "黄金会员", "华东", 5], [3, "黄金会员", "华中", 1], [3, "黄金会员"`

---

## ✅ C06 · 各二级分类的商品数量和平均标价分别是多少？请按平均标价降序排列。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（41 行）
- **耗时**：31.465s（召回 0.003s / 生成 31.45s / 执行 0.012s）｜**token**：输入 2414 + 输出 995 = 3409（1 次调用）
- **召回**：5 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, COUNT(*) AS 商品数, ROUND(AVG(p.price), 2) AS 平均标价 FROM products p JOIN categories c ON c.category_id = p.category_id GROUP BY c.name ORDER BY 平均标价 DESC
```
预期结果（41 行）：`[["电脑办公", 9, "3468.49"], ["手机通讯", 7, "2376.96"], ["大家电", 9, "2138.64"], ["家具", 7, "888.91"], ["影音娱乐", 8, "660.88"], ["生活电器", 9, "417.23"], ["厨房电器", 9, "416.68"], ["白酒", 6, "330.23"], ["智能穿戴", 8, "327.48"], ["奶粉辅食", 6, "277.56"], ["箱包", 7, "226.16"], ["鞋靴", 7, "198.00"], ["啤酒洋酒", 6, "194.63"], ["玩具乐器", 7, "194.31"], ["健身器材", 7, "194.10"], ["文娱乐器", 6, "192.20"], ["女装", 9, "188.87"], ["户外装备", 7, "186`

**模型生成 SQL**
```sql
SELECT c.name AS category_name, COUNT(p.product_id) AS product_count, AVG(p.price) AS avg_price FROM categories c LEFT JOIN products p ON p.category_id = c.category_id WHERE c.level = 2 GROUP BY c.category_id, c.name ORDER BY avg_price DESC LIMIT 1000
```
实际结果：41 行：`[["电脑办公", 9, 3468.487778], ["手机通讯", 7, 2376.961429], ["大家电", 9, 2138.637778], ["家具", 7, 888.912857], ["影音娱乐", 8, 660.875], ["生活电器", 9, 417.233333], ["厨房电器", 9, 416.684444], ["白酒", 6, 330.23], ["智能穿戴", 8, 327.47625], ["奶粉辅食", 6, 277.558333], ["箱包", 7, 226.157143], ["鞋靴", 7, 197.995714], ["啤酒洋酒", 6, 194.631667], ["玩具乐器", 7, 194.312857], ["健身器材", 7, 194.097143], ["文娱乐器", 6, 192.198333], ["女装", 9, 188`

---

## ❌ D01 · 销售额最高的 5 个二级商品分类，请给出分类名称和销售额。

- **维度**：query_type=TopN / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果不符 —— 行内容不同：预期 ('厨房电器', 94320.61)，实际 ('厨房电器', 85754.69)
- **耗时**：50.368s（召回 0.003s / 生成 50.329s / 执行 0.036s）｜**token**：输入 2483 + 输出 2168 = 4651（1 次调用）
- **召回**：7 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.name AS 二级分类, ROUND(SUM(i.subtotal), 2) AS 销售额 FROM order_items i JOIN categories c ON c.category_id = i.category_id GROUP BY c.category_id, c.name ORDER BY 销售额 DESC LIMIT 5
```
预期结果（5 行）：`[["手机通讯", "454525.24"], ["电脑办公", "325461.48"], ["影音娱乐", "206359.24"], ["大家电", "151907.77"], ["厨房电器", "94320.61"]]`

**模型生成 SQL**
```sql
SELECT c.name AS 分类名称, COALESCE(SUM(oi.subtotal), 0) AS 销售额
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN categories c ON oi.category_id = c.category_id
WHERE c.level = 2
  AND o.order_status IN ('已付款', '已发货', '已完成')
GROUP BY c.category_id, c.name
ORDER BY 销售额 DESC
LIMIT 5
```
实际结果：5 行：`[["手机通讯", 416439.11], ["电脑办公", 292626.4], ["影音娱乐", 183479.33], ["大家电", 142490.95], ["厨房电器", 85754.69]]`

---

## ✅ D02 · 客户数量最多的 5 个城市，分别有多少位客户？

- **维度**：query_type=TopN / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（5 行）
- **耗时**：8.473s（召回 0.003s / 生成 8.467s / 执行 0.003s）｜**token**：输入 2467 + 输出 351 = 2818（1 次调用）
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
- **耗时**：87.503s（召回 0.002s / 生成 87.477s / 执行 0.024s）｜**token**：输入 2503 + 输出 2897 = 5400（1 次调用）
- **召回**：8 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.customer_name AS 客户, ROUND(AVG(o.total_amount), 2) AS 平均订单金额 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY 平均订单金额 DESC LIMIT 5
```
预期结果（5 行）：`[["侯嘉豪", "7842.74"], ["陶军", "7462.37"], ["韩文博", "4106.94"], ["胡敏", "3686.56"], ["谭伟东", "3558.98"]]`

**模型生成 SQL**
```sql
SELECT c.customer_name, AVG(o.total_amount) AS avg_order_amount FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY avg_order_amount DESC LIMIT 5
```
实际结果：5 行：`[["侯嘉豪", 7842.735], ["陶军", 7462.367143], ["韩文博", 4106.94], ["胡敏", 3686.56], ["谭伟东", 3558.976667]]`

---

## ✅ D04 · 销量最高的 10 个商品，请给出商品名称和销量（件数）。

- **维度**：query_type=TopN / aggregation=SUM / join=两表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（10 行）
- **耗时**：13.533s（召回 0.002s / 生成 13.528s / 执行 0.002s）｜**token**：输入 2360 + 输出 494 = 2854（1 次调用）
- **召回**：2 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT p.product_name AS 商品, SUM(i.quantity) AS 销量 FROM order_items i JOIN products p ON p.product_id = i.product_id GROUP BY p.product_id, p.product_name ORDER BY 销量 DESC LIMIT 10
```
预期结果（10 行）：`[["稻香 H39 曲奇饼干 500g", "436"], ["润泽 H42 手口湿巾 60抽", "343"], ["伊人 K91 Max 洗衣液 便携装", "260"], ["味珍 M32 手撕肉干 分享装", "237"], ["伊人 T40 Lite 淡香水 正装", "211"], ["麦田 Z52 酱香白酒 礼盒装", "183"], ["花颜 A23 洗衣液 1L", "173"], ["素锦 T16 针织衫 XL码", "169"], ["初本 T95 防晒霜 30ml", "158"], ["果熟 M7 Lite 压榨食用油 5kg", "150"]]`

**模型生成 SQL**
```sql
SELECT product_name AS 商品名称, sales_count AS 销量 FROM products ORDER BY sales_count DESC LIMIT 10
```
实际结果：10 行：`[["稻香 H39 曲奇饼干 500g", 436], ["润泽 H42 手口湿巾 60抽", 343], ["伊人 K91 Max 洗衣液 便携装", 260], ["味珍 M32 手撕肉干 分享装", 237], ["伊人 T40 Lite 淡香水 正装", 211], ["麦田 Z52 酱香白酒 礼盒装", 183], ["花颜 A23 洗衣液 1L", 173], ["素锦 T16 针织衫 XL码", 169], ["初本 T95 防晒霜 30ml", 158], ["果熟 M7 Lite 压榨食用油 5kg", 150]]`

---

## ✅ D05 · 订单数量最少的 3 个销售渠道，分别是多少笔订单？

- **维度**：query_type=TopN / aggregation=COUNT / join=单表 / filter=无 / time=无 / group_order=分组+排序+LIMIT
- **判定**：结果正确 —— 结果集一致（3 行）
- **耗时**：11.622s（召回 0.002s / 生成 11.614s / 执行 0.006s）｜**token**：输入 2504 + 输出 478 = 2982（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT channel AS 渠道, COUNT(*) AS 订单数 FROM orders GROUP BY channel ORDER BY 订单数 ASC LIMIT 3
```
预期结果（3 行）：`[["品牌官网", 309], ["微信小程序", 637], ["抖音商城", 864]]`

**模型生成 SQL**
```sql
SELECT channel AS 销售渠道, COUNT(*) AS 订单数量 FROM orders WHERE channel IS NOT NULL GROUP BY channel ORDER BY 订单数量 ASC LIMIT 3
```
实际结果：3 行：`[["品牌官网", 309], ["微信小程序", 637], ["抖音商城", 864]]`

---

## ❌ D06 · 订单金额合计超过 20000 元的客户有哪些？请给出客户姓名和订单金额合计。

- **维度**：query_type=聚合统计 / aggregation=SUM / join=两表 / filter=HAVING / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行数不同：预期 17 行，实际 15 行
- **耗时**：79.677s（召回 0.002s / 生成 79.669s / 执行 0.006s）｜**token**：输入 2508 + 输出 3089 = 5597（1 次调用）
- **召回**：8 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.customer_name AS 客户, ROUND(SUM(o.total_amount), 2) AS 订单金额合计 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name HAVING SUM(o.total_amount) > 20000 ORDER BY 订单金额合计 DESC
```
预期结果（17 行）：`[["彭雪", "53467.31"], ["陶军", "52236.57"], ["钱芳", "42113.06"], ["胡伟东", "39196.19"], ["杨敏", "31710.96"], ["袁艳", "29506.17"], ["苏浩然", "29345.93"], ["冯军", "27403.20"], ["孟伟", "27393.82"], ["何雨欣", "26634.96"], ["魏伟", "24626.50"], ["段鹏", "24443.41"], ["谭晓雯", "24435.37"], ["崔婉婷", "23009.51"], ["黄雪", "22603.99"], ["任刚", "22218.29"], ["蒋娜", "20133.10"]]`

**模型生成 SQL**
```sql
SELECT customer_name AS 客户姓名, total_amount AS 订单金额合计 FROM customers WHERE total_amount > 20000 ORDER BY 订单金额合计 DESC LIMIT 100
```
实际结果：15 行：`[["陶军", 51947.17], ["彭雪", 51239.49], ["钱芳", 37871.02], ["杨敏", 31392.36], ["胡伟东", 31130.09], ["袁艳", 29185.12], ["冯军", 27044.2], ["孟伟", 25865.77], ["苏浩然", 24724.27], ["魏伟", 24626.5], ["段鹏", 23806.12], ["谭晓雯", 23679.97], ["何雨欣", 22614.02], ["任刚", 21165.49], ["黄雪", 21049.49]]`

---

## ✅ E01 · 状态为已完成的订单，其订单金额合计占全部订单金额的百分之多少？请用百分数表示并保留两位小数。

- **维度**：query_type=占比计算 / aggregation=条件聚合 / join=单表 / filter=条件表达式 / time=无 / group_order=无分组
- **判定**：结果正确 —— 结果集一致（1 行）
- **耗时**：19.833s（召回 0.003s / 生成 19.822s / 执行 0.007s）｜**token**：输入 2524 + 输出 696 = 3220（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT ROUND(SUM(CASE WHEN order_status = '已完成' THEN total_amount ELSE 0 END) * 100.0 / SUM(total_amount), 2) AS 占比 FROM orders
```
预期结果（1 行）：`[["86.22"]]`

**模型生成 SQL**
```sql
SELECT COALESCE(ROUND(SUM(CASE WHEN order_status = '已完成' THEN total_amount ELSE 0 END) * 100 / NULLIF(SUM(total_amount), 0), 2), 0) AS 百分比
FROM orders
LIMIT 1
```
实际结果：1 行：`[[86.22]]`

---

## ✅ E02 · 每个月的订单数量和订单金额合计分别是多少？请按月份从早到晚排列，月份格式为 YYYY-MM。

- **维度**：query_type=时间序列 / aggregation=多聚合 / join=单表 / filter=无 / time=按月 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（22 行）
- **耗时**：28.737s（召回 0.003s / 生成 28.725s / 执行 0.009s）｜**token**：输入 2495 + 输出 906 = 3401（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT DATE_FORMAT(order_time, '%Y-%m') AS 月份, COUNT(*) AS 订单数, ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders GROUP BY 月份 ORDER BY 月份
```
预期结果（22 行）：`[["2025-01", 197, "80939.36"], ["2025-02", 130, "55398.92"], ["2025-03", 166, "55550.55"], ["2025-04", 182, "126926.47"], ["2025-05", 225, "92099.90"], ["2025-06", 263, "152960.01"], ["2025-07", 183, "84996.23"], ["2025-08", 208, "86233.92"], ["2025-09", 220, "112526.40"], ["2025-10", 257, "86783.58"], ["2025-11", 343, "131718.56"], ["2025-12", 316, "146294.92"], ["2026-01", 277, "156361.69"], ["2`

**模型生成 SQL**
```sql
SELECT DATE_FORMAT(order_date, '%Y-%m') AS order_month, COUNT(*) AS order_count, SUM(total_amount) AS total_amount FROM orders GROUP BY DATE_FORMAT(order_date, '%Y-%m') ORDER BY order_month ASC LIMIT 1000
```
实际结果：22 行：`[["2025-01", 197, 80939.36], ["2025-02", 130, 55398.92], ["2025-03", 166, 55550.55], ["2025-04", 182, 126926.47], ["2025-05", 225, 92099.9], ["2025-06", 263, 152960.01], ["2025-07", 183, 84996.23], ["2025-08", 208, 86233.92], ["2025-09", 220, 112526.4], ["2025-10", 257, 86783.58], ["2025-11", 343, 131718.56], ["2025-12", 316, 146294.92], ["2026-01", 277, 156361.69], ["2026-02", 144, 75287.57], ["2`

---

## ✅ E03 · 订单金额高于全部订单平均订单金额的订单一共有多少笔？

- **维度**：query_type=计数 / aggregation=COUNT / join=单表 / filter=标量子查询 / time=无 / group_order=无分组
- **判定**：结果正确 —— 结果集一致（1 行）
- **耗时**：11.295s（召回 0.002s / 生成 11.284s / 执行 0.008s）｜**token**：输入 2498 + 输出 296 = 2794（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT COUNT(*) AS 订单数 FROM orders WHERE total_amount > (SELECT AVG(total_amount) FROM orders)
```
预期结果（1 行）：`[[940]]`

**模型生成 SQL**
```sql
SELECT COUNT(*) AS order_count
FROM orders
WHERE total_amount > (SELECT AVG(total_amount) FROM orders)
LIMIT 1
```
实际结果：1 行：`[[940]]`

---

## ✅ E04 · 标价高于其所属二级分类平均标价的商品有多少个？

- **维度**：query_type=计数 / aggregation=COUNT / join=单表 / filter=相关子查询 / time=无 / group_order=无分组
- **判定**：结果正确 —— 结果集一致（1 行）
- **耗时**：18.334s（召回 0.002s / 生成 18.326s / 执行 0.006s）｜**token**：输入 2318 + 输出 795 = 3113（1 次调用）
- **召回**：0 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT COUNT(*) AS 商品数 FROM products p WHERE p.price > (SELECT AVG(p2.price) FROM products p2 WHERE p2.category_id = p.category_id)
```
预期结果（1 行）：`[[110]]`

**模型生成 SQL**
```sql
SELECT COUNT(*) AS product_count
FROM products p
JOIN (
    SELECT category_id, AVG(price) AS avg_price
    FROM products
    GROUP BY category_id
) c ON p.category_id = c.category_id
WHERE p.price > c.avg_price
LIMIT 1
```
实际结果：1 行：`[[110]]`

---

## ❌ E05 · 各销售渠道的订单金额，分别占全站订单金额的百分之多少？请用百分数表示并保留两位小数。

- **维度**：query_type=占比计算 / aggregation=SUM / join=单表 / filter=标量子查询 / time=无 / group_order=单维分组
- **判定**：结果不符 —— 行内容不同：预期 ('京东', 23.48)，实际 ('京东', 548745.88, 23.48)
- **耗时**：37.939s（召回 0.003s / 生成 37.919s / 执行 0.017s）｜**token**：输入 2523 + 输出 1556 = 4079（1 次调用）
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
  SUM(o.total_amount) AS 订单金额,
  ROUND(SUM(o.total_amount) * 100.0 / NULLIF((SELECT SUM(total_amount) FROM orders), 0), 2) AS 订单金额占比
FROM orders o
WHERE o.channel IS NOT NULL
GROUP BY o.channel
ORDER BY 订单金额 DESC
LIMIT 100
```
实际结果：6 行：`[["京东", 548745.88, 23.48], ["天猫", 521165.81, 22.3], ["线下门店", 455872.72, 19.51], ["抖音商城", 392327.12, 16.79], ["微信小程序", 291341.63, 12.47], ["品牌官网", 127498.31, 5.46]]`

---

## ❌ E06 · 各会员等级客户的人均订单数是多少？请按人均订单数降序排列，保留两位小数。

- **维度**：query_type=聚合统计 / aggregation=多聚合 / join=两表 / filter=无 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('青铜会员', 4.2)，实际 ('青铜会员', 2.96)
- **耗时**：35.602s（召回 0.002s / 生成 35.595s / 执行 0.005s）｜**token**：输入 2383 + 输出 1219 = 3602（1 次调用）
- **召回**：3 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT c.member_level_name AS 会员等级, ROUND(COUNT(*) / COUNT(DISTINCT c.customer_id), 2) AS 人均订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id GROUP BY c.member_level_name ORDER BY 人均订单数 DESC
```
预期结果（4 行）：`[["铂金会员", "57.50"], ["黄金会员", "39.38"], ["白银会员", "17.54"], ["青铜会员", "4.20"]]`

**模型生成 SQL**
```sql
SELECT member_level_name AS 会员等级, ROUND(SUM(total_orders) / COUNT(customer_id), 2) AS 人均订单数 FROM customers GROUP BY member_level_name ORDER BY 人均订单数 DESC LIMIT 100
```
实际结果：4 行：`[["铂金会员", 57.5], ["黄金会员", 39.38], ["白银会员", 17.54], ["青铜会员", 2.96]]`

---

## ❌ E07 · 各一级商品分类的销售额，分别占全站销售额的百分之多少？请用百分数表示并保留两位小数，按占比降序排列。

- **维度**：query_type=占比计算 / aggregation=SUM / join=自关联 / filter=标量子查询 / time=无 / group_order=分组+排序
- **判定**：结果不符 —— 行内容不同：预期 ('图书', 1.9)，实际 ('图书', 38913.42, 1.87)
- **耗时**：112.497s（召回 0.002s / 生成 112.366s / 执行 0.13s）｜**token**：输入 2336 + 输出 4294 = 6630（1 次调用）
- **召回**：0 条知识
- **表召回**：需 2 张、覆盖 2 张（100%），共注入 11 张（零命中，回退整库）

**金标准 SQL**
```sql
SELECT pc.name AS 一级分类, ROUND(SUM(i.subtotal) * 100.0 / (SELECT SUM(subtotal) FROM order_items), 2) AS 占比 FROM order_items i JOIN categories c ON c.category_id = i.category_id JOIN categories pc ON pc.category_id = c.parent_id GROUP BY pc.name ORDER BY 占比 DESC
```
预期结果（10 行）：`[["数码", "45.04"], ["家电", "14.05"], ["服饰", "9.21"], ["美妆", "7.12"], ["食品", "6.72"], ["母婴", "5.24"], ["酒水", "3.69"], ["家居", "3.68"], ["运动", "3.37"], ["图书", "1.90"]]`

**模型生成 SQL**
```sql
SELECT t.一级分类,
       t.销售额,
       CONCAT(ROUND(t.占比, 2), '%') AS 占比
FROM (
    SELECT c1.name AS 一级分类,
           SUM(oi.subtotal) AS 销售额,
           SUM(oi.subtotal) / NULLIF((
               SELECT COALESCE(SUM(oi2.subtotal), 0)
               FROM order_items oi2
               JOIN orders o2 ON oi2.order_id = o2.order_id
               WHERE o2.order_status IN ('已付款', '已发货', '已完成')
           ), 0) * 100 AS 占比
    FROM order_items oi
    JOIN orders o ON oi.order_id = o.order_id
    JOIN categories c2 ON oi.category_id = c2.category_id
    JOIN categories c1 ON c2.parent_id = c1.category_id
    WHERE o.order_status IN ('已付款', '已发货', '已完成')
      AND c1.level = 1
    GROUP BY c1.category_id, c1.name
) t
ORDER BY ROUND(t.占比, 2) DESC
LIMIT 100
```
实际结果：10 行：`[["数码", 950845.91, "45.67%"], ["家电", 297797.32, "14.30%"], ["服饰", 191284.79, "9.19%"], ["食品", 140121.11, "6.73%"], ["美妆", 138991.56, "6.68%"], ["母婴", 107233.15, "5.15%"], ["家居", 76915.9, "3.69%"], ["酒水", 73499.18, "3.53%"], ["运动", 66404.3, "3.19%"], ["图书", 38913.42, "1.87%"]]`

---

## ✅ E08 · 每个季度的订单数量和订单金额合计分别是多少？请按季度从早到晚排列，季度格式为 2026Q1。

- **维度**：query_type=时间序列 / aggregation=多聚合 / join=单表 / filter=无 / time=按季度 / group_order=分组+排序
- **判定**：结果正确 —— 结果集一致（8 行）
- **耗时**：43.263s（召回 0.006s / 生成 43.242s / 执行 0.015s）｜**token**：输入 2500 + 输出 1684 = 4184（1 次调用）
- **召回**：8 条知识
- **表召回**：需 1 张、覆盖 1 张（100%），共注入 11 张

**金标准 SQL**
```sql
SELECT CONCAT(YEAR(order_time), 'Q', QUARTER(order_time)) AS 季度, COUNT(*) AS 订单数, ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders GROUP BY 季度 ORDER BY 季度
```
预期结果（8 行）：`[["2025Q1", 493, "191888.83"], ["2025Q2", 670, "371986.38"], ["2025Q3", 611, "283756.55"], ["2025Q4", 916, "364797.06"], ["2026Q1", 633, "377196.81"], ["2026Q2", 860, "332309.65"], ["2026Q3", 764, "381174.21"], ["2026Q4", 53, "33841.98"]]`

**模型生成 SQL**
```sql
SELECT CONCAT(DATE_FORMAT(order_date, '%Y'), 'Q', QUARTER(order_date)) AS quarter_label, COUNT(*) AS order_count, COALESCE(SUM(total_amount), 0) AS total_amount FROM orders GROUP BY quarter_label ORDER BY quarter_label LIMIT 100
```
实际结果：8 行：`[["2025Q1", 493, 191888.83], ["2025Q2", 670, 371986.38], ["2025Q3", 611, 283756.55], ["2025Q4", 916, 364797.06], ["2026Q1", 633, 377196.81], ["2026Q2", 860, 332309.65], ["2026Q3", 764, 381174.21], ["2026Q4", 53, 33841.98]]`

---
