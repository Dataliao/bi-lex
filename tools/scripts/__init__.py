"""独立脚本（每个文件都能 `python tools/scripts/<name>.py` 直接跑）。

与 `tools/commands/` 的区别：
- `commands/` 是**统一入口的子命令**，参数由 `tools/cli.py` 统一装配，日常操作用它；
- `scripts/` 是**一次性或专项脚本**（冷启动、分阶段验收、评测、诊断、导出），
  保留独立 `__main__`，便于在论文里直接引用某次验收的输出。

    cold_start.py       一键冷启动：建表 → 画像 → 词典候选 → 放行 → 快照 → 别名 → 题库
    load_gold.py        题库导入            load_alias_seed.py  别名种子导入
    fix_alias_status.py 别名状态对齐（幂等）
    verify_s2/s7/s8/s9  各阶段验收自检（零 token）
    eval_recall.py      检索质量评估（Top-3 命中率 / 表召回）
    rejudge.py          离线重判（零 token）  replay_cli.py  多轮回放
    diagnose_chain.py   单题链路诊断报告（markdown）
    export_audit.py     审计导出（xlsx / csv）
"""
