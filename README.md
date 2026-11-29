<div align="center">

# bi-lex

**用中文提问，拿回结果表和一条可复核的只读 SQL**

词典驱动，不是模型驱动：先把库里真实长什么样讲清楚，再让模型写 SQL。

[![Python](https://img.shields.io/badge/Python-3.11--3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-%E2%89%A50.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/Vue-3.5-4FC08D?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)](https://www.mysql.com/)
[![tests](https://img.shields.io/badge/tests-319%20passing%20%2F%201%20known%20failing-yellow)](#测试)

[快速开始](#快速开始) · [工作原理](#工作原理) · [配置](#配置) · [路线图](#路线图) · [设计文档](./NL2SQL项目技术报告_汇报版_2026-11-29.md)

</div>

---

## 简介

中文 NL2SQL 的失败大多不是语法错，而是**用户说法与库内表示对不上**：用户说「黑卡会员」，库里存的是「铂金会员」；说「上月」，模型自己用 `CURDATE()` 推，月末跨年就算错，而且错得不报错。

bi-lex 的思路是在生成之前把这层差距补上——从业务库自动采集字段口径、枚举取值与 JOIN 路径，人工审核后物化成**不可变的知识快照**，检索命中后注入 Prompt。系统宁可认输（输出 `-- INSUFFICIENT_INFO`），也不编造枚举值和表名。

适合的场景：内部 BI 取数、固定业务库的问答式报表。不适合：任意库即插即用、多轮复杂分析。

## 特性

- **口径与事实分离** — `biz_desc`（这列是什么）与 `usage_rule`（什么时候该过滤）是两个字段、两个 Prompt 区，避免把列级事实读成查询级条件。
- **确定性召回** — 自研 AC 自动机做长串优先的精确匹配，向量只负责补召回；列值联动、关系拉入都是规则而非概率，同一问题两次检索结果完全一致。
- **知识可发布不可变** — 词典序列化成冻结 JSON，内容哈希去重，生成列约束保证「最多一个当前版本」；切换快照等于换索引，不重启、不串味。
- **关系只有一份** — 外键与推断边统一落在画像表，推断要过包含度、父列唯一性、竞争唯一性三道闸，再物化进发布快照。
- **三层只读防护** — AST 守卫（单条 SELECT / 表白名单 / 禁库名限定）→ 只读事务 → 语句超时，任何一层单独都不够。
- **失败分类修复** — 语法错与列不存在带错误原文重试；结果为空走**白名单换值**（只换库里真实存在的取值）；超时与无权限直接降级。
- **每问留痕** — SQL、token、耗时、命中条目、修复动作全部落 `query_trace`，前端逐块展示「到底喂了什么」。

## 工作原理

```mermaid
flowchart LR
    Q["中文问题"] --> N["归一化<br/>时间 / 量词"]
    N --> R["词典召回<br/>AC + 压缩扫描 + 向量"]
    R --> C["上下文裁剪<br/>术语/取值/关系"]
    C --> P["Prompt 装配<br/>结构 + 口径 + 时间基准"]
    P --> G["生成 SQL"]
    G --> V{"守卫"}
    V -->|拦截| X["失败 / 重试"]
    V -->|通过| E[("执行<br/>只读 + 超时")]
    E -->|"空结果"| S["白名单换值"]
    S --> E
    E --> A["结果 + SQL + 痕迹"]
    X --> G
```

1. **采集**：`profile` 只读扫描业务库，产出 11 张表的结构、127 列的事实、18 条通过三闸的关系。
2. **建库**：`lexicon` 把事实灌成候选条目，人工放行后物化成发布快照。
3. **问答**：`engine.pipeline` 一次跑完归一化、召回、生成、守卫、执行、修复，全程留痕。
4. **进化**：投喂「问题 + 正确 SQL」，挖掘出术语 / 同义词 / 口径三类候选，逐条审核后上线。

## 快速开始

### 环境要求

- Python 3.11 – 3.12（用 [uv](https://docs.astral.sh/uv/) 管理依赖）
- MySQL 8.x（业务库需事先存在，系统库可自动创建）
- Node.js 20+（仅前端需要）

### 1. 安装

```bash
git clone https://github.com/<your-name>/bi-lex.git
cd bi-lex

uv sync              # 运行时依赖
uv sync --extra dev  # 另加 pytest / locust
```

### 2. 配置

```bash
cp .env.example .env
```

最少填这五项：

```ini
MYSQL_DATABASE=your_business_db   # 业务库名，必须已存在
MYSQL_USER=root
MYSQL_PASSWORD=
LLM_API_KEY=sk-xxx                # 任意 OpenAI 兼容端点
LLM_MODEL=your-model-name         # 不写死模型名，必须显式配置
```

`SECRET_KEY` 一旦确定不要再改——数据源连接串用它加密，换了旧密文解不开。

### 3. 启动

```bash
python main.py --check   # 先跑自检：连库 / 身份指纹 / 只读权限
python main.py           # http://127.0.0.1:5055
```

启动会自动建库建表、校验「画像库 == 执行库」，并在首次运行时采集一次画像。

### 4. 建知识

```bash
python tools/cli.py lexicon bootstrap   # 画像 → 词典条目（candidate）
python tools/cli.py lexicon promote     # 开发期放行 candidate → active
python tools/cli.py lexicon snapshot    # 物化发布快照并切指针
```

也可以直接调接口：`POST /api/lexicon/build`，`{"promote": true}`。改完条目**必须重建快照**才生效——快照是冻结的，读侧不查活表。

### 5. 前端（可选）

```bash
cd lex-vue3
npm install
cp .env.example .env    # BI_LEX_API 指向后端
npm run dev             # http://localhost:5173
```

`/` 是测试台（召回明细、真实 Prompt、SQL、结果、修复动作），`/review` 是知识审核台。生产构建用 `npm run build`，history 路由需要在服务器上配置 rewrite 到 `index.html`。

### 验证

```bash
curl http://127.0.0.1:5055/healthz
```

返回双库连通状态、身份指纹、模型是否配置、当前发布快照号（`null` 表示词典还没发布）。

## 项目结构

```
bi-lex/
├─ api/          HTTP 层：routers（协议）/ services（用例）/ schemas（契约）
├─ engine/       生成引擎：normalize · recall · context · generate · guard · execute · repair
│  ├─ pipeline.py    唯一主链路
│  └─ mining/        SQL 挖掘：digest → prompt → agent → validate → store
├─ lexicon/      词典：AC 自动机 · 向量索引 · 发布快照 · 四态状态机
├─ profile/      画像：采集 · 关系三闸 · 语义类型 · 身份自检
├─ db/           数据层：11 张表的 ORM · 只读连接 · 建表自举
├─ config/       唯一配置源
├─ llm/          大模型唯一出口
├─ tools/        CLI 与脚本
├─ tests/        27 个文件 / 320 条用例
├─ lex-vue3/     Vue3 前端
└─ data/         运行时产物（logs / vector，均不入库）
```

`tests/test_layering.py` 会静态扫描 import 方向：`routers` 不得直接依赖 `db` / `engine`，新能力一律加在 `services`。

## 配置

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `5055` | 监听地址 |
| `MYSQL_DATABASE` | 必填 | 业务库；执行、画像、口径文件都跟着它走 |
| `SYS_MYSQL_DATABASE` | `bi_lex` | 系统库，11 张表 |
| `DB_AUTO_INIT` | `true` | 缺表时按模型自动建表 |
| `PROFILE_AUTO_INIT` | `true` | 无画像时启动自动采一次 |
| `LLM_MODEL` / `LLM_BASE_URL` | 必填 / DashScope 兼容端点 | 模型名不写死 |
| `EMBEDDING_MODEL` | 空 | 留空 = 只用 AC 精确召回 |
| `MAX_ROWS` | `500` | 结果行数上限，同时写进强制 LIMIT |
| `STATEMENT_TIMEOUT_MS` | `5000` | 语句级超时 |
| `MAX_REPAIR_ATTEMPTS` | `2` | 带错误反馈重试上限 |
| `SCHEMA_PRUNE_MIN_CHARS` | `6000` | 结构注入闸门：`<0` 不裁 / `=0` 总裁 / `>0` 按字符数 |

## 测试

```bash
pytest -q
```

当前基线：**320 条 / 约 13 秒 / 1 条失败**。唯一红色是 `test_recall.py::test_alias_seed_hits_real_snapshot`——别名种子文件的路径还指向已删除的 `legacy/` 目录，属于路径未同步，检索逻辑本身正常。

测试直连真实系统库（会写 `query_trace` 与发布版本），没有做环境隔离，跑之前请确认连的是哪个库。

## 路线图

- [x] 画像 → 词典 → 召回 → 生成 → 守卫 → 执行的完整链路
- [x] 挖掘 → 逐条审核 → 上线 → 重建发布的知识闭环
- [x] 三层只读防护 + 五类错误分派修复 + 每问留痕
- [ ] 别名种子迁入 `data/` 并按库名分文件（修掉那条红灯）
- [ ] 口径知识按库外置：补 `data/rules/business_v2.json`
- [ ] 守卫支持 CTE：`WITH t AS (...) SELECT ... FROM t` 目前会被误判为越权表
- [ ] 在当前业务库上重跑准确率基线（结果集比对工具已就绪，缺题库与金标准）
- [ ] API Key + 角色 + 审计表
- [ ] Dockerfile 与 CI

## 已知限制

- **单进程**：AC / 向量 / 确定性索引都在进程内，构建锁是 `threading.Lock`，`--workers > 1` 会得到多份索引。
- **无鉴权**：知识上线与词典构建都是匿名接口，定位是内网单人工具。
- **不追求任意库可用**：知识是跟着业务库走的资产，换库需要重新采集与补充口径。

## 文档

| 文档 | 内容 |
|---|---|
| [技术报告（汇报版）](./NL2SQL项目技术报告_汇报版_2026-11-29.md) | 架构、七个关键设计决策、实测数据、边界 |
| [技术报告（评审底稿）](./NL2SQL项目技术报告_2026-11-28.md) | 逐条问题清单与证据（部分路径已随精简失效） |
| [前端说明](./lex-vue3/README.md) | 页面与设计取舍（接口清单早于精简，以本文为准） |

## 说明

个人项目，代码与文档仍在整理中；数据库结构、接口与配置项都可能变动。
