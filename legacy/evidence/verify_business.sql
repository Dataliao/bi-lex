-- ============================================================================
-- business 数据集 · 自洽性校验脚本
-- ============================================================================
-- 用法（不写 USE，库名由命令行指定，便于在副本库上校验）：
--     mysql -h127.0.0.1 -P3306 -uroot -p business_v2 --table < verify_business.sql
--
-- 判定标准：**所有检查项的结果都应为 0**（行数统计项除外）。
-- 覆盖：金额链路、聚合字段回填、时间链、状态与流水一致性、区域行政区划、
--       商品销售约束、枚举合法性、外键完整性。
-- ============================================================================

SELECT '===== 一、各表行数（供核对，非 0 通过项） =====' AS 检查分组;
SELECT 'categories' AS 表名, COUNT(*) AS 行数 FROM categories
UNION ALL SELECT 'brands', COUNT(*) FROM brands
UNION ALL SELECT 'products', COUNT(*) FROM products
UNION ALL SELECT 'customers', COUNT(*) FROM customers
UNION ALL SELECT 'addresses', COUNT(*) FROM addresses
UNION ALL SELECT 'orders', COUNT(*) FROM orders
UNION ALL SELECT 'order_items', COUNT(*) FROM order_items
UNION ALL SELECT 'payments', COUNT(*) FROM payments
UNION ALL SELECT 'shipments', COUNT(*) FROM shipments
UNION ALL SELECT 'reviews', COUNT(*) FROM reviews
UNION ALL SELECT 'cart_items', COUNT(*) FROM cart_items;

SELECT '===== 二、金额链路（原则 2：必须能由明细推导） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM order_items WHERE ABS(subtotal - unit_price * quantity) > 0.01) AS 行小计不等于单价乘数量,
 (SELECT COUNT(*) FROM orders o WHERE ABS(o.goods_amount -
    (SELECT IFNULL(SUM(i.subtotal), 0) FROM order_items i WHERE i.order_id = o.order_id)) > 0.01) AS 商品金额不等于明细合计,
 (SELECT COUNT(*) FROM orders WHERE ABS(total_amount - (goods_amount - discount_amount + shipping_fee)) > 0.01) AS 订单金额公式不符,
 (SELECT COUNT(*) FROM orders o WHERE o.item_count <>
    (SELECT IFNULL(SUM(i.quantity), 0) FROM order_items i WHERE i.order_id = o.order_id)) AS 商品件数与明细不符;

SELECT '===== 三、空值与状态金额（原则 3 + 状态对应） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM orders WHERE discount_amount IS NULL) AS 优惠金额为空,
 (SELECT COUNT(*) FROM orders WHERE shipping_fee IS NULL) AS 运费为空,
 (SELECT COUNT(*) FROM orders WHERE order_status = '待付款' AND paid_amount <> 0) AS 待付款却有支付金额,
 (SELECT COUNT(*) FROM orders WHERE order_status = '已取消' AND paid_amount <> 0) AS 已取消却有支付金额,
 (SELECT COUNT(*) FROM orders WHERE order_status IN ('已付款','已发货','已完成','已退款')
    AND ABS(paid_amount - total_amount) > 0.01) AS 已支付但支付额不等于订单金额,
 (SELECT COUNT(*) FROM orders WHERE order_status = '已退款' AND ABS(refund_amount - total_amount) > 0.01) AS 已退款但退款额不符,
 (SELECT COUNT(*) FROM orders WHERE order_status <> '已退款' AND refund_amount <> 0) AS 未退款却有退款额,
 (SELECT COUNT(*) FROM orders WHERE paid_amount - refund_amount < -0.01) AS 净收款为负;

SELECT '===== 四、聚合字段回填（原则 2：冗余字段必须等于明细） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM customers c WHERE c.total_orders <>
    (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.customer_id)) AS 累计订单数不符,
 (SELECT COUNT(*) FROM customers c WHERE ABS(c.total_amount -
    (SELECT IFNULL(SUM(o.total_amount), 0) FROM orders o
      WHERE o.customer_id = c.customer_id AND o.order_status IN ('已付款','已发货','已完成'))) > 0.01) AS 累计消费金额不符,
 (SELECT COUNT(*) FROM customers c WHERE c.member_level <>
    CASE WHEN c.total_amount < 5000 THEN 1 WHEN c.total_amount < 20000 THEN 2
         WHEN c.total_amount < 50000 THEN 3 ELSE 4 END) AS 会员等级与消费不符,
 (SELECT COUNT(*) FROM products p WHERE p.sales_count <>
    (SELECT IFNULL(SUM(i.quantity), 0) FROM order_items i WHERE i.product_id = p.product_id)) AS 商品销量不符,
 (SELECT COUNT(*) FROM products p WHERE p.review_count <>
    (SELECT COUNT(*) FROM reviews r WHERE r.product_id = p.product_id)) AS 商品评价数不符,
 (SELECT COUNT(*) FROM products p WHERE (p.rating IS NULL) <>
    (p.review_count = 0)) AS 评分空值与评价数矛盾,
 (SELECT COUNT(*) FROM products p WHERE p.rating IS NOT NULL AND ABS(p.rating -
    (SELECT AVG(r.rating) FROM reviews r WHERE r.product_id = p.product_id)) > 0.01) AS 商品评分不符;

SELECT '===== 五、时间链（order_time ≤ pay_time ≤ ship_time ≤ finish_time ≤ 当前） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM orders o JOIN customers c ON c.customer_id = o.customer_id
   WHERE o.order_time <= c.register_at) AS 订单早于客户注册,
 (SELECT COUNT(*) FROM orders WHERE pay_time IS NOT NULL AND pay_time < order_time) AS 支付早于下单,
 (SELECT COUNT(*) FROM orders WHERE ship_time IS NOT NULL AND pay_time IS NOT NULL AND ship_time < pay_time) AS 发货早于支付,
 (SELECT COUNT(*) FROM orders WHERE finish_time IS NOT NULL AND ship_time IS NOT NULL AND finish_time < ship_time) AS 完成早于发货,
 (SELECT COUNT(*) FROM orders WHERE cancel_time IS NOT NULL AND cancel_time < order_time) AS 取消早于下单,
 (SELECT COUNT(*) FROM orders WHERE refund_time IS NOT NULL AND ship_time IS NOT NULL AND refund_time < ship_time) AS 退款早于发货,
 (SELECT COUNT(*) FROM orders WHERE order_time > NOW() OR pay_time > NOW() OR ship_time > NOW()
    OR finish_time > NOW() OR cancel_time > NOW() OR refund_time > NOW()) AS 存在未来时间,
 (SELECT COUNT(*) FROM shipments WHERE deliver_time IS NOT NULL AND deliver_time < ship_time) AS 签收早于发货;

SELECT '===== 六、状态与流水一致性（未发生的业务不得有流水） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM payments p JOIN orders o ON o.order_id = p.order_id
   WHERE o.order_status IN ('待付款','已取消')) AS 未支付订单却有支付流水,
 (SELECT COUNT(*) FROM shipments s JOIN orders o ON o.order_id = s.order_id
   WHERE o.order_status IN ('待付款','已付款','已取消')) AS 未发货订单却有物流单,
 (SELECT COUNT(*) FROM reviews r JOIN orders o ON o.order_id = r.order_id
   WHERE o.order_status <> '已完成') AS 未完成订单却有评价,
 (SELECT COUNT(*) FROM orders o
   WHERE o.order_status IN ('已付款','已发货','已完成','已退款')
     AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.order_id = o.order_id)) AS 已支付订单缺支付流水,
 (SELECT COUNT(*) FROM orders o WHERE o.order_status IN ('已发货','已完成','已退款')
     AND NOT EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.order_id)) AS 已发货订单缺物流单,
 (SELECT COUNT(*) FROM orders o WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.order_id)) AS 无明细的订单,
 (SELECT COUNT(*) FROM payments p JOIN orders o ON o.order_id = p.order_id
   WHERE ABS(p.amount - o.paid_amount) > 0.01) AS 支付流水金额与订单不符;

SELECT '===== 七、区域行政区划（城市必须真实归属其大区） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM customers WHERE NOT CASE region
    WHEN '华北' THEN city IN ('北京市','天津市','石家庄市','太原市','呼和浩特市','唐山市','保定市')
    WHEN '华东' THEN city IN ('上海市','南京市','杭州市','苏州市','无锡市','宁波市','合肥市','济南市','青岛市','福州市','厦门市')
    WHEN '华南' THEN city IN ('广州市','深圳市','东莞市','佛山市','南宁市','海口市')
    WHEN '华中' THEN city IN ('武汉市','长沙市','郑州市','南昌市','宜昌市','洛阳市')
    WHEN '西南' THEN city IN ('成都市','重庆市','昆明市','贵阳市','绵阳市','遵义市')
    WHEN '西北' THEN city IN ('西安市','兰州市','乌鲁木齐市','银川市','西宁市','宝鸡市')
    WHEN '东北' THEN city IN ('沈阳市','大连市','长春市','哈尔滨市','鞍山市','吉林市')
    ELSE FALSE END) AS 客户城市与区域不匹配,
 (SELECT COUNT(*) FROM addresses WHERE NOT CASE region
    WHEN '华北' THEN city IN ('北京市','天津市','石家庄市','太原市','呼和浩特市','唐山市','保定市')
    WHEN '华东' THEN city IN ('上海市','南京市','杭州市','苏州市','无锡市','宁波市','合肥市','济南市','青岛市','福州市','厦门市')
    WHEN '华南' THEN city IN ('广州市','深圳市','东莞市','佛山市','南宁市','海口市')
    WHEN '华中' THEN city IN ('武汉市','长沙市','郑州市','南昌市','宜昌市','洛阳市')
    WHEN '西南' THEN city IN ('成都市','重庆市','昆明市','贵阳市','绵阳市','遵义市')
    WHEN '西北' THEN city IN ('西安市','兰州市','乌鲁木齐市','银川市','西宁市','宝鸡市')
    WHEN '东北' THEN city IN ('沈阳市','大连市','长春市','哈尔滨市','鞍山市','吉林市')
    ELSE FALSE END) AS 地址城市与区域不匹配,
 (SELECT COUNT(*) FROM orders o JOIN customers c ON c.customer_id = o.customer_id
   WHERE o.region <> c.region OR o.city <> c.city) AS 订单区域城市与客户不一致;

SELECT '===== 八、商品与枚举 =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM order_items i JOIN products p ON p.product_id = i.product_id
   WHERE p.is_active = 0) AS 已下架商品仍有销售记录,
 (SELECT COUNT(*) FROM products WHERE stock < 0) AS 库存为负,
 (SELECT COUNT(*) FROM products WHERE price < cost_price) AS 标价低于成本价,
 (SELECT COUNT(*) FROM orders WHERE order_status NOT IN ('待付款','已付款','已发货','已完成','已取消','已退款')) AS 订单状态非法,
 (SELECT COUNT(*) FROM customers WHERE member_level NOT IN (1,2,3,4)) AS 会员等级非法,
 (SELECT COUNT(*) FROM customers WHERE gender NOT IN (0,1,2)) AS 性别非法,
 (SELECT COUNT(*) FROM reviews WHERE rating NOT IN (1,2,3,4,5)) AS 评分非法,
 (SELECT COUNT(*) FROM categories WHERE level NOT IN (1,2)) AS 分类层级非法,
 (SELECT COUNT(*) FROM categories WHERE level = 2 AND parent_id IS NULL) AS 二级分类缺父级;

SELECT '===== 九、外键完整性（孤儿行） =====' AS 检查分组;
SELECT
 (SELECT COUNT(*) FROM categories c LEFT JOIN categories p ON p.category_id = c.parent_id
   WHERE c.parent_id IS NOT NULL AND p.category_id IS NULL) AS 分类父级孤儿,
 (SELECT COUNT(*) FROM products x LEFT JOIN categories c ON c.category_id = x.category_id WHERE c.category_id IS NULL) AS 商品分类孤儿,
 (SELECT COUNT(*) FROM products x LEFT JOIN brands b ON b.brand_id = x.brand_id WHERE b.brand_id IS NULL) AS 商品品牌孤儿,
 (SELECT COUNT(*) FROM addresses x LEFT JOIN customers c ON c.customer_id = x.customer_id WHERE c.customer_id IS NULL) AS 地址客户孤儿,
 (SELECT COUNT(*) FROM orders x LEFT JOIN customers c ON c.customer_id = x.customer_id WHERE c.customer_id IS NULL) AS 订单客户孤儿,
 (SELECT COUNT(*) FROM orders x LEFT JOIN addresses a ON a.address_id = x.address_id WHERE a.address_id IS NULL) AS 订单地址孤儿,
 (SELECT COUNT(*) FROM order_items x LEFT JOIN orders o ON o.order_id = x.order_id WHERE o.order_id IS NULL) AS 明细订单孤儿,
 (SELECT COUNT(*) FROM order_items x LEFT JOIN products p ON p.product_id = x.product_id WHERE p.product_id IS NULL) AS 明细商品孤儿,
 (SELECT COUNT(*) FROM payments x LEFT JOIN orders o ON o.order_id = x.order_id WHERE o.order_id IS NULL) AS 支付订单孤儿,
 (SELECT COUNT(*) FROM shipments x LEFT JOIN orders o ON o.order_id = x.order_id WHERE o.order_id IS NULL) AS 物流订单孤儿,
 (SELECT COUNT(*) FROM reviews x LEFT JOIN products p ON p.product_id = x.product_id WHERE p.product_id IS NULL) AS 评价商品孤儿,
 (SELECT COUNT(*) FROM cart_items x LEFT JOIN customers c ON c.customer_id = x.customer_id WHERE c.customer_id IS NULL) AS 购物车客户孤儿;

-- ============================================================================
-- 全部检查项的期望结果：均为 0（第一节的"各表行数"除外）
-- ============================================================================
