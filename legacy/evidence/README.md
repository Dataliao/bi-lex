# legacy/evidence —— 重建前证据冻结区（只读）

来源仓库：`bi-nl2sql-self-evolve/`
冻结点：git tag **`pre-rebuild`** → commit `89db2b4`
冻结时间：2026-11-04
搬运方式：文件级原样复制（未做任何改写、格式化或字段重命名）

本目录对应《系统重构改造计划（推翻重做版·第二稿）》§0.3 的 E1~E5。
**禁止在新系统运行时代码中写本目录**，也禁止用新逻辑"顺手修一下"这里的数据——
一旦改写，S7 的退步门槛就失去基准。

## 清单

| # | 资产 | 位置 | 校验（sha256 前 16 位） |
| --- | --- | --- | --- |
| E1 | 34 题标注 v2（含 `expect_rows`、六维 `dims`、`subset`、`equiv_min_tables`、`value_alias_required`） | `questions/questions_v2.json` | `f16d8c919d572d0e` |
| E1a | 34 题 v1（历史版本，仅供对照，不再作为基准） | `questions/questions_v1.json` | `ace5c9f003c02b36` |
| E1b | 金标准 v3 + 答案对照 + 别名种子 | `questions/gold_set/` | 目录，见文件 |
| E2 | 判定口径（compare 逻辑所在脚本，整脚本搬运） | `eval_nl2sql_accuracy.py` | `d1480fb51ee7bebe` |
| E2a | 基线存档/对比脚本（`save` / `diff`） | `eval_baseline.py` | `eba2d8bf3c6d1dca` |
| E2b | 题集校验脚本（连库执行 + 行数 + 表名解析） | `verify_questions.py` | — |
| E3 | 12 次运行留档（含逐题记录、run_meta、token_usage） | `runs/` | 12 个 run 目录 / 60 个 json·jsonl |
| E4 | 负结论与设计教训原文 | `constraints/` | 4 篇 worklog |
| E5 | business_v2 建库脚本（11 表 / 29,920 行） | `business_full.sql` | `904c789ff4ed98de` |
| E5a | 58 项数据集校验脚本 | `verify_business.sql` | `c7ff7b81c9a3f3c6` |

## 基线数字（E3 内可复核）

| 运行 | 配置 | 准确率 | token |
| --- | --- | --- | --- |
| `20261017_business_v2` | 裁剪开 / 无注释 | 25/34 | — |
| `20261018_control_nocomment` | 裁剪关 / 无注释 | 25/34 | 89,109 |
| `20261018_p0_full` | 裁剪关 / 注释开 | 20/34 | 132,647 |
| **`20261018_p05_full`** | 裁剪关 / 无注释 + 指令层规则 | **31/34（91.18%）** | 100,747 |
| `20261018_p05c_full` | 同上 + mysql 规则 | 31/34（91.18%） | 111,462 |

**读法**：两次同为 31 但构成不同（D06 一对一错），只能读作 91%±3%，
不得表述为"稳定 91%"。以上均为单次运行、单模型。

## 每个 run 目录里有什么

| 文件 | 内容 |
| --- | --- |
| `records.jsonl` | 逐题记录：id / question / generated_sql / exec_ok / verdict / 行数比对 / 缺失表 |
| `summary.json` | 汇总：正确数、准确率、表召回、token 合计 |
| `run_meta.json` | 运行配置快照：模型、方言、裁剪阈值、注释开关、题集指纹 |
| `token_usage.jsonl` | 每次 LLM 调用的 token 明细 |
| `run_log.md` | 人读的运行说明与结论 |

## 复现命令（在旧仓库、tag `pre-rebuild` 上）

```bash
git -C bi-nl2sql-self-evolve checkout pre-rebuild
./.venv/Scripts/python.exe scripts/eval_nl2sql_accuracy.py --db business_v2
```

⚠️ 全量 34 题约 10 万 token/轮。除 S0 基线外，不要为新系统跑评测时复用旧脚本的运行壳，
只复用 `compare` 判定口径（E2）。
