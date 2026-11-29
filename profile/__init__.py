"""画像包（L1/L2）：把业务库的"事实"采集下来，供生成层只读消费。

    source.py     连接与身份校验（启动自检的第一道门）
    collector.py  扫表/列/枚举/取值分布，产出结构快照
    relations.py  外键与隐含关联的推断
    semantics.py  列语义类型与命名特征的规则推导（不用模型判）
    crypto.py     data_source 里连接串的加密/解密
    service.py    对外只读接口：get_schema / latest_schema_id
    coldstart.py  一张快照都没有时的自动采集

依赖方向：**本包不 import engine**（画像层不知道有生成器），由 `test_layering.py` 强制。
"""
