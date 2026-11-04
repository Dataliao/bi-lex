### K1 无知识依赖（对照组，6 题）

#### N01

**问**：订单总数是多少？

- 知识维度：K1 无知识依赖（对照组）　结构维度：单表 / COUNT / 过滤 无 / 时间 无
- 口径与判据：字面直译，不依赖任何业务知识

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 订单总数 FROM orders
```

期望结果（1 行）：

| 订单总数 |
| --- |
| 5000 |

#### N02

**问**：各订单状态分别有多少笔订单？请按订单数从高到低排列。

- 知识维度：K1 无知识依赖（对照组）　结构维度：单表 / COUNT / 过滤 无 / 时间 无
- 口径与判据：枚举值直接中文存储，无需值映射

参考答案（金标准 SQL）：

```sql
SELECT order_status AS 订单状态, COUNT(*) AS 订单数 FROM orders GROUP BY order_status ORDER BY 订单数 DESC
```

期望结果（6 行）：

| 订单状态 | 订单数 |
| --- | --- |
| 已完成 | 4294 |
| 已退款 | 311 |
| 已取消 | 281 |
| 已发货 | 93 |
| 已付款 | 12 |
| 待付款 | 9 |

#### N03

**问**：商品数量最多的 3 个品牌分别是多少？请按商品数降序排列。

- 知识维度：K1 无知识依赖（对照组）　结构维度：两表 / COUNT / 过滤 无 / 时间 无
- 口径与判据：表名与题面词直接对应

参考答案（金标准 SQL）：

```sql
SELECT b.name AS 品牌, COUNT(*) AS 商品数 FROM products p JOIN brands b ON b.brand_id = p.brand_id GROUP BY b.brand_id, b.name ORDER BY 商品数 DESC, b.name LIMIT 3
```

期望结果（3 行）：

| 品牌 | 商品数 |
| --- | --- |
| 睿科 | 12 |
| 味珍 | 11 |
| 青野 | 10 |

#### N04

**问**：购买件数最多的 5 个商品分别是多少？请按件数降序排列。

- 知识维度：K1 无知识依赖（对照组）　结构维度：两表 / SUM / 过滤 无 / 时间 无
- 口径与判据：明细表聚合的基准题

参考答案（金标准 SQL）：

```sql
SELECT p.product_name AS 商品, SUM(i.quantity) AS 件数 FROM order_items i JOIN products p ON p.product_id = i.product_id GROUP BY p.product_id, p.product_name ORDER BY 件数 DESC, p.product_name LIMIT 5
```

期望结果（5 行）：

| 商品 | 件数 |
| --- | --- |
| 稻香 H39 曲奇饼干 500g | 436 |
| 润泽 H42 手口湿巾 60抽 | 343 |
| 伊人 K91 Max 洗衣液 便携装 | 260 |
| 味珍 M32 手撕肉干 分享装 | 237 |
| 伊人 T40 Lite 淡香水 正装 | 211 |

#### N05

**问**：商品分为在售与已下架两组，各有多少个商品？请分别用「在售」「已下架」标注。

- 知识维度：K1 无知识依赖（对照组）　结构维度：单表 / COUNT / 过滤 条件表达式 / 时间 无
- 口径与判据：题面已给定分组标签，测条件表达式而非知识

参考答案（金标准 SQL）：

```sql
SELECT CASE WHEN is_active = 1 THEN '在售' ELSE '已下架' END AS 状态, COUNT(*) AS 商品数 FROM products GROUP BY 状态 ORDER BY 状态
```

期望结果（2 行）：

| 状态 | 商品数 |
| --- | --- |
| 在售 | 293 |
| 已下架 | 7 |

#### N06

**问**：以库中最新下单时间所在月份为基准，其上一个月（自然月）的订单数是多少？

- 知识维度：K1 无知识依赖（对照组）　结构维度：单表 / COUNT / 过滤 子查询 / 时间 相对时间
- 口径与判据：相对时间以库内最大值为锚点，不依赖系统时钟，可复现

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 订单数 FROM orders WHERE DATE_FORMAT(order_time, '%Y-%m') = DATE_FORMAT(DATE_SUB((SELECT MAX(order_time) FROM orders), INTERVAL 1 MONTH), '%Y-%m')
```

期望结果（1 行）：

| 订单数 |
| --- |
| 286 |


### K2 术语映射（6 题）

#### T01

**问**：成交均价最高的 5 个二级分类分别是多少？请按均价降序排列，保留两位小数。

- 知识维度：K2 术语映射　结构维度：两表 / AVG / 过滤 无 / 时间 无
- 歧义对：成交价 vs 标价
- 口径与判据：「成交均价」须取明细成交单价 order_items.unit_price，而非商品标价 products.price

参考答案（金标准 SQL）：

```sql
SELECT c.name AS 二级分类, ROUND(AVG(i.unit_price), 2) AS 成交均价 FROM order_items i JOIN categories c ON c.category_id = i.category_id GROUP BY c.category_id, c.name ORDER BY 成交均价 DESC, c.name LIMIT 5
```

期望结果（5 行）：

| 二级分类 | 成交均价 |
| --- | --- |
| 电脑办公 | 3465.98 |
| 大家电 | 2253.77 |
| 手机通讯 | 2091.53 |
| 影音娱乐 | 1090.14 |
| 家具 | 890.61 |

#### T02

**问**：各注册渠道的客户数分别是多少？请按客户数降序排列。

- 知识维度：K2 术语映射　结构维度：单表 / COUNT / 过滤 无 / 时间 无
- 歧义对：注册渠道 vs 下单渠道
- 口径与判据：「注册渠道」在 customers.channel，与 orders.channel（下单渠道）是两个概念

参考答案（金标准 SQL）：

```sql
SELECT channel AS 注册渠道, COUNT(*) AS 客户数 FROM customers GROUP BY channel ORDER BY 客户数 DESC
```

期望结果（6 行）：

| 注册渠道 | 客户数 |
| --- | --- |
| 京东 | 231 |
| 线下门店 | 228 |
| 天猫 | 215 |
| 抖音商城 | 165 |
| 微信小程序 | 117 |
| 品牌官网 | 44 |

#### T03

**问**：支付金额最高的 3 个月份分别是多少？请给出月份（YYYY-MM）与支付金额降序排列。

- 知识维度：K2 术语映射　结构维度：单表 / SUM / 过滤 WHERE / 时间 绝对时间
- 歧义对：支付时间 vs 下单时间
- 口径与判据：「支付」须用 pay_time 与 paid_amount，不能用 order_time 与 total_amount；须排除未支付订单

参考答案（金标准 SQL）：

```sql
SELECT DATE_FORMAT(pay_time, '%Y-%m') AS 支付月份, ROUND(SUM(paid_amount), 2) AS 支付金额 FROM orders WHERE pay_time IS NOT NULL GROUP BY 支付月份 ORDER BY 支付金额 DESC LIMIT 3
```

期望结果（3 行）：

| 支付月份 | 支付金额 |
| --- | --- |
| 2026-03 | 145196.34 |
| 2025-12 | 144663.24 |
| 2025-06 | 143518.77 |

#### T04

**问**：各下单渠道的商品金额合计分别是多少元？请按金额降序排列。

- 知识维度：K2 术语映射　结构维度：单表 / SUM / 过滤 无 / 时间 无
- 歧义对：商品金额 vs 订单金额
- 口径与判据：「商品金额」= orders.goods_amount（不含运费、不扣优惠）；用 total_amount 会混入运费与优惠

参考答案（金标准 SQL）：

```sql
SELECT channel AS 下单渠道, ROUND(SUM(goods_amount), 2) AS 商品金额合计 FROM orders GROUP BY channel ORDER BY 商品金额合计 DESC
```

期望结果（6 行）：

| 下单渠道 | 商品金额合计 |
| --- | --- |
| 京东 | 546692.89 |
| 天猫 | 519305.67 |
| 线下门店 | 455675.74 |
| 抖音商城 | 390678.91 |
| 微信小程序 | 290431.52 |
| 品牌官网 | 126913.44 |

#### T05

**问**：各支付方式的支付金额合计分别是多少元？请按金额降序排列。

- 知识维度：K2 术语映射　结构维度：单表 / SUM / 过滤 无 / 时间 无
- 歧义对：支付流水方式 vs 订单支付方式
- 口径与判据：支付流水在 payments.method；orders.pay_method 是订单上的冗余列，二者同名不同源

参考答案（金标准 SQL）：

```sql
SELECT method AS 支付方式, ROUND(SUM(amount), 2) AS 支付金额 FROM payments GROUP BY method ORDER BY 支付金额 DESC
```

期望结果（7 行）：

| 支付方式 | 支付金额 |
| --- | --- |
| 微信支付 | 836697.43 |
| 支付宝 | 697528.11 |
| 京东支付 | 226373.64 |
| 抖音支付 | 166891.91 |
| 花呗 | 137099.16 |
| 银行卡 | 123403.31 |
| 现金 | 24829.25 |

#### T06

**问**：累计消费金额最高的 5 位客户分别是多少？请给出客户姓名与累计消费金额。

- 知识维度：K2 术语映射　结构维度：单表 / 无 / 过滤 无 / 时间 无
- 歧义对：预聚合列 vs 明细重算
- 口径与判据：customers.total_amount 是预聚合列，口径为「已付款/已发货/已完成」，不含已取消与已退款；用 SUM(orders.total_amount) 会把已取消/已退款算进来

参考答案（金标准 SQL）：

```sql
SELECT customer_name AS 客户, total_amount AS 累计消费金额 FROM customers ORDER BY total_amount DESC, customer_id LIMIT 5
```

期望结果（5 行）：

| 客户 | 累计消费金额 |
| --- | --- |
| 陶军 | 51947.17 |
| 彭雪 | 51239.49 |
| 钱芳 | 37871.02 |
| 杨敏 | 31392.36 |
| 胡伟东 | 31130.09 |


### K3 值别名（4 题）

#### V01

**问**：黑卡会员一共下了多少笔订单？

- 知识维度：K3 值别名　结构维度：两表 / COUNT / 过滤 WHERE / 时间 无
- 需注入别名：「黑卡会员」→「铂金会员」
- 口径与判据：库内最高等级为「铂金会员」，业务口语称「黑卡」；无别名知识时无法匹配

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 订单数 FROM orders o JOIN customers c ON c.customer_id = o.customer_id WHERE c.member_level_name = '铂金会员'
```

期望结果（1 行）：

| 订单数 |
| --- |
| 115 |

#### V02

**问**：江浙沪的客户一共有多少人？

- 知识维度：K3 值别名　结构维度：单表 / COUNT / 过滤 WHERE / 时间 无
- 需注入别名：「江浙沪」→「华东」
- 口径与判据：库内大区为「华东」，业务口语常称「江浙沪」；需区域别名

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 客户数 FROM customers WHERE region = '华东'
```

期望结果（1 行）：

| 客户数 |
| --- |
| 304 |

#### V03

**问**：自营站一共产生了多少笔订单？

- 知识维度：K3 值别名　结构维度：单表 / COUNT / 过滤 WHERE / 时间 无
- 需注入别名：「自营站」→「品牌官网」
- 口径与判据：「自营站」对应渠道值「品牌官网」；六个渠道里它体量最小（44 单），错配即会明显偏离

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 订单数 FROM orders WHERE channel = '品牌官网'
```

期望结果（1 行）：

| 订单数 |
| --- |
| 309 |

#### V04

**问**：已妥投的订单金额合计是多少元？请保留两位小数。

- 知识维度：K3 值别名　结构维度：单表 / SUM / 过滤 WHERE / 时间 无
- 需注入别名：「已妥投」→「已完成」
- 口径与判据：物流语义「已妥投」对应订单状态「已完成」；库内状态无「妥投」字样

参考答案（金标准 SQL）：

```sql
SELECT ROUND(SUM(total_amount), 2) AS 订单金额合计 FROM orders WHERE order_status = '已完成'
```

期望结果（1 行）：

| 订单金额合计 |
| --- |
| 2014947.62 |


### K4 指标口径（5 题）

#### M01

**问**：全站 GMV 是多少元？请保留两位小数。

- 知识维度：K4 指标口径　结构维度：单表 / SUM / 过滤 无 / 时间 无
- 口径与判据：GMV 口径：订单金额合计，含运费、扣优惠，不剔退款

参考答案（金标准 SQL）：

```sql
SELECT ROUND(SUM(total_amount), 2) AS GMV FROM orders
```

期望结果（1 行）：

| GMV |
| --- |
| 2336951.47 |

#### M02

**问**：全站实际收入是多少元？请保留两位小数。

- 知识维度：K4 指标口径　结构维度：单表 / SUM / 过滤 无 / 时间 无
- 口径与判据：实际收入口径：累计支付额减累计退款额（库内注释已明确该等式）；已退款订单保留原支付额，故不能用 paid_amount 直接当收入

参考答案（金标准 SQL）：

```sql
SELECT ROUND(SUM(paid_amount) - SUM(refund_amount), 2) AS 实际收入 FROM orders
```

期望结果（1 行）：

| 实际收入 |
| --- |
| 2088703.97 |

#### M03

**问**：全站客单价是多少元？请保留两位小数。

- 知识维度：K4 指标口径　结构维度：单表 / 比值 / 过滤 无 / 时间 无
- 口径与判据：客单价口径：订单金额合计 ÷ 订单数；分母是订单数而非客户数

参考答案（金标准 SQL）：

```sql
SELECT ROUND(SUM(total_amount) / COUNT(*), 2) AS 客单价 FROM orders
```

期望结果（1 行）：

| 客单价 |
| --- |
| 467.39 |

#### M04

**问**：订单退款率是多少？请用百分数表示并保留两位小数。

- 知识维度：K4 指标口径　结构维度：单表 / 条件聚合 / 过滤 条件表达式 / 时间 无
- 口径与判据：退款率口径：订单数口径（已退款订单数 ÷ 订单总数），不是金额口径

参考答案（金标准 SQL）：

```sql
SELECT ROUND(SUM(CASE WHEN order_status = '已退款' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS 退款率 FROM orders
```

期望结果（1 行）：

| 退款率 |
| --- |
| 6.22 |

#### M05

**问**：全站毛利率是多少？请用百分数表示并保留两位小数。

- 知识维度：K4 指标口径　结构维度：两表 / 比值 / 过滤 无 / 时间 无
- 口径与判据：毛利率口径：(成交额 − 成本额) ÷ 成交额；成本须用 products.cost_price × 明细数量，不能用标价 price

参考答案（金标准 SQL）：

```sql
SELECT ROUND((SUM(i.subtotal) - SUM(p.cost_price * i.quantity)) * 100.0 / SUM(i.subtotal), 2) AS 毛利率 FROM order_items i JOIN products p ON p.product_id = i.product_id
```

期望结果（1 行）：

| 毛利率 |
| --- |
| 35.57 |


### K5 关系提示（5 题）

#### R01

**问**：订单数最多的 5 个区县分别是多少？请按订单数降序排列。

- 知识维度：K5 关系提示　结构维度：两表 / COUNT / 过滤 无 / 时间 无
- 口径与判据：区县只在 addresses.district，orders 表无此列，必须经 address_id 连接；orders 自带的 region/city 冗余列在这里帮不上忙

参考答案（金标准 SQL）：

```sql
SELECT a.district AS 区县, COUNT(*) AS 订单数 FROM orders o JOIN addresses a ON a.address_id = o.address_id GROUP BY a.district ORDER BY 订单数 DESC, a.district LIMIT 5
```

期望结果（5 行）：

| 区县 | 订单数 |
| --- | --- |
| 良庆区 | 123 |
| 龙华区 | 115 |
| 竞秀区 | 107 |
| 路北区 | 101 |
| 武昌区 | 100 |

#### R02

**问**：各快递公司已签收的订单数分别是多少？请按订单数降序排列。

- 知识维度：K5 关系提示　结构维度：单表 / COUNT / 过滤 WHERE / 时间 无
- 口径与判据：物流状态只在 shipments，订单表无承运商与物流状态，无法绕开

参考答案（金标准 SQL）：

```sql
SELECT company AS 快递公司, COUNT(*) AS 签收订单数 FROM shipments WHERE status = '已签收' GROUP BY company ORDER BY 签收订单数 DESC
```

期望结果（7 行）：

| 快递公司 | 签收订单数 |
| --- | --- |
| 顺丰速运 | 965 |
| 中通快递 | 786 |
| 圆通速递 | 725 |
| 韵达快递 | 595 |
| 京东物流 | 545 |
| 邮政EMS | 386 |
| 极兔速递 | 292 |

#### R03

**问**：评价数不少于 20 条的品牌中，平均评分最高的 5 个品牌分别是多少？请按评分降序排列，保留两位小数。

- 知识维度：K5 关系提示　结构维度：三表 / AVG / 过滤 HAVING / 时间 无
- 口径与判据：评价→商品→品牌须两跳；products.rating 是冗余列，但题面限定「评价数不少于 20 条」，须回到 reviews 实算，不能用冗余列

参考答案（金标准 SQL）：

```sql
SELECT b.name AS 品牌, ROUND(AVG(r.rating), 2) AS 平均评分 FROM reviews r JOIN products p ON p.product_id = r.product_id JOIN brands b ON b.brand_id = p.brand_id GROUP BY b.brand_id, b.name HAVING COUNT(*) >= 20 ORDER BY 平均评分 DESC, b.name LIMIT 5
```

期望结果（5 行）：

| 品牌 | 平均评分 |
| --- | --- |
| 贝安 | 4.71 |
| 云章 | 4.64 |
| 老窖 | 4.46 |
| 素造 | 4.38 |
| 麦田 | 4.38 |

#### R04

**问**：加入过购物车、但从未出现在任何订单明细里的商品有多少个？

- 知识维度：K5 关系提示　结构维度：两表 / COUNT / 过滤 NOT EXISTS / 时间 无
- 口径与判据：购物车与订单明细之间没有外键约束，须靠 product_id 反连接；误用内连接会得到 0 或错值

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 商品数 FROM (SELECT DISTINCT product_id FROM cart_items) c WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.product_id = c.product_id)
```

期望结果（1 行）：

| 商品数 |
| --- |
| 4 |

#### R05

**问**：尚未收到任何评价的订单有多少笔？

- 知识维度：K5 关系提示　结构维度：两表 / COUNT / 过滤 LEFT JOIN 空值 / 时间 无
- 口径与判据：须用外连接找「不存在」；写成 INNER JOIN 会得到 0 行或 2598 的补集

参考答案（金标准 SQL）：

```sql
SELECT COUNT(*) AS 订单数 FROM orders o LEFT JOIN reviews r ON r.order_id = o.order_id WHERE r.review_id IS NULL
```

期望结果（1 行）：

| 订单数 |
| --- |
| 2402 |

