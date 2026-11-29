"""词典包（L3）：业务术语的存储、状态机、快照与检索底座。

    store.py      快照读取与基座查询（`load_snapshot` 是检索唯一入口）
    state.py      六态状态机与合法迁移（唯一真源，模型层不再另存一份）
    build.py      一次构建的编排（entity → alias → 状态 → 快照）
    bootstrap.py  列名/注释 → 业务术语的候选生成
    ac.py         精确匹配用的 Aho-Corasick 自动机
    vector.py     向量索引（按 snapshot_id 隔离的 Chroma 集合）
    alias_seed.py 别名种子导入与状态对齐

依赖方向：不 import engine / profile；只依赖 db / config / llm / telemetry。
"""
