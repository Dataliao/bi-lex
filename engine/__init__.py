"""生成引擎包（L4）：一次问答从"中文句子"走到"可执行 SQL"的全部环节。

一个文件 = 一个环节，文件名即环节名（写论文时按这个顺序讲）：

    归一化    normalize.py     时间量词解析、问题指纹归一
    召回      recall.py        AC 精确召回 + 向量补召回 + 值消歧候选
    上下文    context.py       召回结果 → Prompt 上下文（裁剪 + 渲染）
    复用      deterministic.py 命中已确认 SQL 时直接执行，不调模型（双路径之一）
    生成      generate.py      拼 Prompt、调模型、解析出 SQL
    守卫      guard.py         只读白名单、越权表、禁用关键字
    执行      execute.py       只读事务 + 超时 + 错误分类
    修复      repair.py        五类错误的处置决策（重试 / 换值 / 降级）
    留痕      trace.py         每次问答与每个修复动作落库
    回写      writeback.py     把"这次跑得怎么样"回写成演化信号
    编排      pipeline.py      把上面这些串成一条链（**核心模块**）
    诊断      diagnosis.py     把链路摊开给测试台看（只读探针）
    回放      replay.py        离线复跑同一批题，验证改动前后是否等价
    审计      audit.py         事后查一次问答 / 一个词条
    evolution/                 变更集 → 回放 → 签署 → 回滚（知识上线流程）

依赖方向：engine 可依赖 profile / lexicon / db / llm；**不许**反向被它们 import，
也不许直接查 `lexicon.repository`（只能吃 `DictionaryContext`）。
"""
