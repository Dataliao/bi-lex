# bi-lex —— BI 业务词典自进化系统（重建版）

> 依据《系统重构改造计划（推翻重做版·第二稿）》全量重建。
> 旧仓库 `../bi-nl2sql-self-evolve/` 已冻结（tag `pre-rebuild`），只读参照，**不设兼容层、不双写**。

## 当前进度

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| S0 | 证据冻结：34 题 v2、12 次运行留档、建库脚本、负结论原文 | ✅ |
| S1 | 骨架 / 分层 / 一次建齐 21 表 / settings / llm 客户端 / `/healthz` | ✅ |
| S2 | 纵切：一条链路贯通（画像→词典→检索→生成→执行→留痕） | ✅ |
| S3 | 接入与结构采集（密文连接 / 连通自检 / 启动校验） | ✅ |
| S4 | 画像与证据链（语义类型 / 命名特征 / 关系三闸 / 置信度 / 幂等） | ✅ |
| S5 | 词典状态机 + 冷启动 candidate（六态 36 组合） | ✅（部分：变更集待 S8） |
| S6 | 检索与对齐（AC + 向量 + 别名 + 消歧，Top-3 94.1%） | ✅ |
| S7 | 生成 / 校验 / 修复 / 双路径（34 题门槛待统一回归） | ✅ 部分 |
| S8 | 自进化闭环（信号 → 候选 → 回放 → 签署 → 回滚） | ✅ |
| S9 | 时效巡检与审计（stale 降权不下架 / 双向追溯 / 审计只读） | ✅ |
| S10 | 实验与回归（34 题门槛 / 三档判据效度 / 性能） | 下一步 |
| S11 | 页面完整与演示 | ⬜ |

## 快速开始

```bash
cp .env.example .env        # 填 LLM_MODEL / LLM_API_KEY / MYSQL_* 与 SYS_MYSQL_DATABASE
uv venv --python 3.11 .venv
uv pip install -e ".[dev]"

# 建表（21 张，MySQL 库 bi_lex）
./.venv/Scripts/alembic.exe upgrade head

# 跑测试
./.venv/Scripts/python.exe -m pytest

# 起服务
./.venv/Scripts/python.exe -m uvicorn api.main:app --port 5055
curl http://127.0.0.1:5055/healthz
```

## 目录

```
config/      唯一配置源（模型名、阈值、库连接全部走配置，代码里不写死）
llm/         大模型唯一出口（chat / chat_json，带 timeout + 重试 + token 计量）
db/          base / 21 张表模型 / 会话 / 迁移
profile/     画像（M1 采集 + M2 事实）：采集 → 事实 → 证据 → 服务
lexicon/     词典（M3）：条目 / 别名 / 证据 / 版本 / 变更集 / 快照 / 指针 / 审计
engine/      生成与执行（M4）：上下文渲染 / 生成 / 守卫 / 执行 / 修复 / 双路径
api/         HTTP 层（路由只做协议转换，取数走 service.py）
telemetry/   日志与痕迹
tools/       命令行工具
tests/       分层守卫 + 健康检查 + 无硬编码
legacy/      冻结证据区（只读）
docs/        设计约束表等
```

## 两条硬规矩

1. **`docs/设计约束表.md` 是设计约束，不是建议。** 违反任一条等于重踩旧系统已经付过学费的坑。
2. **`legacy/evidence/` 只读。** 一旦改写，S7 的退步门槛就失去基准。
