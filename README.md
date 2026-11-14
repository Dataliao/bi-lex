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

# 建表：启动服务时自动完成（缺表则按 词典/画像/运行 三类补齐，库不存在则先建空库）
# 也可以手工执行：./.venv/Scripts/alembic.exe upgrade head

# 跑测试
./.venv/Scripts/python.exe -m pytest

# 起服务（监听地址与端口取 .env 的 APP_HOST / APP_PORT）
./.venv/Scripts/python.exe main.py
# 等价写法：./.venv/Scripts/python.exe -m uvicorn api.main:app --port 5055
curl http://127.0.0.1:5055/healthz
```

启动日志里带 `系统表` 关键字的几行就是建表结果，可直接判断库里有表还是没有：

```
系统表检查：库=mysql:127.0.0.1:3306/bi_lex 应有 21 张（3 类：词典/画像/运行）
系统表[词典] 8 张：已存在 0/8，缺失 8 张（lex_alias, ...）→ 自动创建
系统表创建完成：新建 21 张（column_profile, ...）
系统表就绪：21/21 张齐全（本次新建 21，失败 0）
```

第二次启动则是 `系统表已存在：21/21 张齐全，跳过建表`。
需要把 DDL 交给发布流程时，设 `DB_AUTO_INIT=false`，启动只检查不建表。

表建好后紧接着是**冷启动画像**：一张 schema 快照都没有时自动采集一次
（否则 `engine.pipeline` 第一步 `get_schema()` 就抛"还没有任何画像快照"）；
已有快照则跳过，结构变更后要重采请手工跑 `profile run`：

```
画像为空，开始冷启动画像：源=business_v2
画像完成 snapshot=1 表=11 列=127 关系=18(通过 18/18) 质量=1.0 复用=False
冷启动画像完成：snapshot=1 表=11 列=127 关系通过 18/18 质量=1.0 复用=False
```

同理可用 `PROFILE_AUTO_INIT=false` 关闭。词典与题库属于**内容**，放行要人判断，启动不自动做，
换新机器跑一条命令补齐（全幂等，重复跑只打印"无变化"）：

```bash
./.venv/Scripts/python.exe tools/cold_start.py              # 建表→画像→词典候选→放行→快照→别名→题库
./.venv/Scripts/python.exe tools/cold_start.py --no-promote # 不放行（生产首次上线）
```

完成后 `/healthz` 的 `snapshot_id` 非 null，说明检索层真的能拿到条目。
少了这一步的典型症状是：服务启动成功，但每个问题都答得像瞎猜。

**也可以不敲命令**：前端测试台侧栏有「词典」卡（`GET /api/lexicon/status` + `POST /api/lexicon/build`），
空词典会用警告色标出来，点「构建词典」跑的是同一个 `lexicon.build.build_lexicon`——
与脚本、与 `--no-promote` 行为完全一致。接口同步执行（300 条约 4 秒），
并发点两下第二下会拿到 409，不会重复跑状态迁移。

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
