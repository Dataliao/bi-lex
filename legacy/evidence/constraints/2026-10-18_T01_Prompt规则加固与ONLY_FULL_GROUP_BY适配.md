# 2026-10-18 / T01 · Prompt 指令层加固（规则 5/7/8/9）与 MySQL ONLY_FULL_GROUP_BY 适配

- **状态**：`已验证`（全量 34 题单次运行 31/34；**代码尚未提交**）
- **关联任务**：前置 `2026-10-18/P0`（注释进 Schema，见 `.workbuddy/memory/2026-10-18.md`，未建独立日志）；后续 `未建`
- **Git 基线**：分支 `feat/relation-graph-p0` @ `eebd12b`（`fix(schema): 注释注入默认关闭（全量实测净负 5 题）`）

---

## 1. 任务编号与名称

`T01` · Prompt 指令层加固（规则 5/7/8/9）与 MySQL ONLY_FULL_GROUP_BY 适配

## 2. 修改背景与问题描述

上午 P0 任务把外键与列注释注入 Schema 后，全量实测准确率从 25/34 掉到 20/34（净负 5 题），
根因是**注释越界**：`customers.total_amount` 的注释写的是"仅统计已付款/已发货/已完成订单"，
模型把它当成**查询级口径**，9 道题多加了 `order_status` 过滤。

由此得出的结论是：**注释是"数据"，模型会当全局事实；消歧必须在"指令"层，数据层不成立。**
本次任务就是按这个结论，把"指令层"补齐——把规则写进 system prompt，而不是继续在注释里做文章。

同时，P0 任务还暴露了两类与注释无关、但同样被评测抓到的缺陷：
1. 模型输出多余列（E05/E07 只问占比却同时输出分子分母）；
2. 模型自选 `LIMIT 100`，而执行层上限是 500 行，导致 246 行的结果被**静默截断**（B04）；
3. 跨方言风险：MySQL 默认 `sql_mode` 含 `ONLY_FULL_GROUP_BY`，SQLite 不会报错，切换到 MySQL 后
   一批"SELECT 写表达式、GROUP BY 写同属性的另一列"的 SQL 直接报 1055。

## 3. 修改前的行为或问题现象

基线运行 `data/eval/runs/20261018_control_nocomment/`（2026-10-18 14:17，34 题，mysql/business_v2）：
准确率 **25/34 = 73.53%**，9 题判错：

| 题号 | 现象 | 生成 SQL 中的具体问题 |
| --- | --- | --- |
| A03 | wrong_result | 用 `member_level`（数字码）分组输出，应为 `member_level_name` |
| B03 | wrong_result | 同上 |
| B06 | wrong_result | 同上，且 `ORDER BY c.member_level` |
| B08 | wrong_result | `LIMIT 100` → 需要 246 行，被截断 |
| C05 | wrong_result | `member_level` 分组 → 分组数不足 21 行 |
| D06 | wrong_result | 直接取 `customers.total_amount` 当"订单金额合计"，未做聚合 |
| E06 | wrong_result | `SUM(total_orders)/COUNT(customer_id)`，用预聚合列当订单总数（实际 2.96 vs 预期 4.20） |
| E07 | exec_error | 自关联方向错误，一级分类全 0.0 |
| E08 | exec_error | MySQL 1055：`SELECT` 写 `CONCAT(YEAR(order_date),...)`，`GROUP BY` 写 `YEAR(order_date), QUARTER(order_date)` |

## 4. 本次修改的目标和验收标准

- **目标**：在 system prompt 与 MySQL 方言规则里，为上述四类缺陷补上**显式、可执行**的约束。
- **验收标准**：
  - [x] 全量 34 题准确率 ≥ 25/34（不回退）
  - [x] 规则以"指令"形式给出，不改注释内容、不改数据
  - [x] `LIMIT` 数值与执行层上限一致
  - [x] 逐字节回归基准同步更新（`tests/test_prompt_dialect.py` 全通过）
  - [x] 单测实际执行并留证

实测达成：**31/34 = 91.18%**（+6 题，无回退）。

## 5. 问题根因、分析过程及相关证据

**已确认原因**（逐个 SQL 对比 `20261018_control_nocomment` 与 `20261018_p05_full` 的 `records.jsonl`）：

| 题号 | 根因 | 证据 |
| --- | --- | --- |
| A03 / B03 / B06 / C05 | 没有区分"同属性成对列"：`member_level`（数字码）与 `member_level_name`（可读名） | 两版 SQL 唯一实质差异就是 `member_level` → `member_level_name` |
| B08 | `LIMIT 100` 截断 246 行结果 | 两版 SQL 唯一差异是 `LIMIT 100` → `LIMIT 500` |
| E05 | 输出多余列（占比题同时输出分子分母） | 新增规则 9 后判对 |
| B04 | 同 B08 的截断 | `p05_comment_*` 阶段仍错、`p05b_*` 阶段修正后判对 |
| E08 | MySQL `ONLY_FULL_GROUP_BY` | 报错原文见 `p05_full/run_log.md` 的 E08 段：`(1055, "Expression #1 of SELECT list is not in GROUP BY clause...")` |

**可能原因**（推断，未证实）：

- D06 由错转对：基线 SQL 直接取 `customers.total_amount`（预聚合列）当订单金额合计；p05 改为在
  `orders` 上 `SUM(...) + HAVING`。**没有找到哪一条新规则能直接解释这次改动**，不排除是该题的采样波动。
  待验证方式：同一配置重复运行 3 次，看 D06 是否稳定判对。

## 6. 解决思路、备选方案及最终选择理由

| 方案 | 做法 | 结论 |
| --- | --- | --- |
| A | 继续在字段注释里写清口径 | **已否证**：P0 实测净负 5 题（25→20） |
| B | 在 system prompt 补规则（指令层） | **采用**：实测 25→31 |
| C | 改 Schema 渲染层，隐藏 `member_level` 等冗余列 | 未采用：侵入大，且 `member_level` 在过滤场景仍需要；会破坏"A01/B01 用等价冗余列仍判对"的既有行为 |
| D | 改列名 / 改库结构 | 未采用：属于改数据迁就模型，换库即失效，不可复现 |

**最终选择 B。理由**：指令层可以覆盖所有列、所有方言，不动数据、不动渲染，且与 P0 的结论一致——
"注释提供事实，prompt 提供指令"。规则可独立回退，评测能立刻验证。

## 7. 具体修改的文件、函数、接口、配置和数据结构

| 文件 | 位置 | 改动 |
| --- | --- | --- |
| `src/modules/sql_gen/prompt.py` | `SYSTEM_PROMPT_TEMPLATE`（约 L58~L66） | 改写第 5 条（`LIMIT 500` 并说明原因）；新增第 7、8、9 条 |
| `src/modules/sql_gen/prompt.py` | 模板注释块（约 L41~L46） | 加 `.. warning::`，声明第 5 条数值与 `sql_exec.executor.DEFAULT_MAX_ROWS` 必须一致 |
| `src/db/dialects/mysql.py` | `MYSQL = DialectSpec(...)` 的 `rules` 元组（约 L43~L52） | 追加 2 条：`ONLY_FULL_GROUP_BY` 的 SELECT/GROUP BY 一致性；派生表聚合值不得作为非聚合列引用 |
| `tests/test_prompt_dialect.py` | `_LEGACY_SYSTEM_PROMPT_SQLITE` 常量（约 L46~L75） | 同步逐字节基准：加入 5/7/8/9 条新文本 |
| `tests/test_prompt_dialect.py` | 同一常量上方的注释（约 L46~L57） | 把"改造前基准"改为"当前基准"，并加"演进记录"两条（2026-10-18 上午 / 下午） |
| `tests/test_prompt_dialect.py` | `run()` 内断言文案（约 L125） | 断言名改为"System Prompt 空规则时与基准逐字节一致" |

配置项：无新增。`SCHEMA_INCLUDE_COMMENT` 仍默认 `false`（`src/config/settings.py:443`），本次未改。

## 8. 核心实现原理、关键算法、公式或伪代码

核心是**把"模型看不出来的隐含约束"写成可执行指令**。四条规则分别对应一类物理表示歧义：

```text
规则 5（数值对齐）:
  prompt 里的 LIMIT 数值  ==  executor.DEFAULT_MAX_ROWS  (= 500, src/modules/sql_exec/executor.py:43)
  否则模型自选更小的值 → 结果被静默截断 → 评测判"行内容不符"，且没有任何报错提示
  ⚠ 耦合关系：改任一边必须同步改另一边

规则 7（注释作用域）:
  注释只描述"字段自身是什么"，不描述"这条查询该怎么过滤"
  → 禁止据注释为整条查询追加 WHERE

规则 8（成对列消歧）:
  若存在 (X, X_name) 两列同指一个属性：
    分组、输出、排序 → 一律用 X_name
    过滤            → 用 X（数字码）
    必须按 X 排序时  → 把 X 一并写进 GROUP BY（否则 MySQL 报 1055）

规则 9（输出列对齐）:
  输出列数 == 问题所问指标数；不输出中间列/辅助列
  （E05/E07 曾因多输出分子分母被判错）
```

MySQL 方言规则新增两条，属于**同一约束在方言层的第二道保险**（prompt 是通用层，dialect rules 是方言层）：

```text
1) SELECT / ORDER BY 中出现的非聚合列必须都在 GROUP BY 中；
   GROUP BY / ORDER BY 要么复用别名，要么写与 SELECT 完全相同的表达式。
2) 引用派生表/子查询的聚合值时，直接写标量子查询放在 SELECT 中；
   不要 CROSS JOIN 派生表后在 SELECT 里引用其非聚合列。
```

## 9. 测试方法、执行命令、运行环境和实际测试结果

- **环境**：Windows 11 / Python 3.11（`./.venv/Scripts/python.exe`）/ 方言 `mysql` / 库 `business_v2`
  （MySQL 9.2.0 @127.0.0.1:3306）/ 模型 `qwen3.8-27b`（`transport=auto`，34 题各 1 次调用）

**单测（实际执行，2026-10-18 18:03）**

```bash
./.venv/Scripts/python.exe tests/test_prompt_dialect.py
# 实际输出：测试结果：通过 33 项，失败 0 项
```

**评测（四次运行，均已完成）**

```bash
# 12 题子集（基线错题：B01,B02,B03,B04,B05,B06,B07,C05,D01,E05,E06,E07）
python scripts/eval_nl2sql_accuracy.py --db business_v2 \
  --ids B01,B02,B03,B04,B05,B06,B07,C05,D01,E05,E06,E07 --out data/eval/runs/<run_id>
# 全量
python scripts/eval_nl2sql_accuracy.py --db business_v2 --out data/eval/runs/20261018_p05_full
```

| run_id | 完成时间 | 题数 | 准确率 | token | 错题 |
| --- | --- | --- | --- | --- | --- |
| `20261018_p05_comment_on` | 17:20:15 | 12 | 8/12 (66.67%) | 46,208 | B06, E05, E06, E07 |
| `20261018_p05_comment_off` | 17:26:04 | 12 | 8/12 (66.67%) | 35,892 | B04, E05, E06, E07 |
| `20261018_p05b_comment_on` | 17:35:31 | 12 | 10/12 (83.33%) | 51,156 | E06, E07 |
| `20261018_p05b_comment_off` | 17:46:17 | 12 | 10/12 (83.33%) | 43,174 | E06, E07 |
| `20261018_p05_full` | 18:02:02 | **34** | **31/34 (91.18%)** | 100,747 | E06, E07, E08 |

> `p05` 与 `p05b` 的差别在代码 diff 中**无法区分**（两次运行期间工作区内容一致），
> 差异应为两次独立采样；因此 **`p05_full` 才是本次改动的正式证据**，`p05`/`p05b` 只作过程记录。

## 10. 修改前后的行为差异与指标变化

| 指标 | 修改前 `control_nocomment` | 修改后 `p05_full` | 差值 |
| --- | --- | --- | --- |
| 准确率 | 73.53%（25/34） | **91.18%（31/34）** | **+17.65pp（+6 题）** |
| SQL 可用率 | — | 100% | — |
| 执行成功率 | — | 97.06%（1 题 1055 报错） | — |
| 总 token | 89,109 | 100,747 | +11,638（+13.1%） |
| 平均每题 token | — | 2,963.1 | — |
| 总墙钟时间 | — | 928.2s（平均 27.3s/题） | — |

**逐题翻转**（严格集合对比，无回退）：

- 由错转对（6 题）：`A03` `B03` `B06` `B08` `C05` `D06`
- 由对转错（0 题）：无

**注释开关的边际影响**（12 题子集，两两对比）：
- `p05` 阶段：on 丢 `B06`、off 丢 `B04` → **互有胜负，净 0**；
- `p05b` 阶段：on / off 均为 10/12，错题集合完全相同（`E06` `E07`）→ **本子集上注释开关无差异**。

## 11. 对其他模块、接口、数据和既有功能的潜在影响

1. **所有走 `PromptBuilder` 的方言**都会带上第 5/7/8/9 条（这是通用层规则，不是 MySQL 专属）。
   SQLite 下规则 8 也成立（`member_level` 与 `member_level_name` 并存是 business 数据集的特性），
   但 sqlite 不会因排序报 1055，影响较小。
2. **`prompt.py` 与 `executor.py` 之间新增隐性耦合**：`LIMIT 500` 是硬编码在 prompt 文本里的，
   与 `DEFAULT_MAX_ROWS` 不是同一个常量。已用注释标注，但**没有测试守卫**。
   改 `DEFAULT_MAX_ROWS` 而不改 prompt，会重新引发"静默截断"，且不报错。
3. **`tests/test_prompt_dialect.py` 的逐字节基准需要人工同步**：任何 prompt 文案改动都会让它失败。
   这是设计意图（在 diff 里留下痕迹），但意味着"改 prompt 必须同时改测试"。
4. **不影响**：Schema 渲染、知识库、召回、SQL 校验、执行层逻辑均未改；`SCHEMA_INCLUDE_COMMENT`
   默认值未变；未新增依赖。
5. **数据层无改动**：没有改 `questions.json`、金标准 SQL、库结构。

## 12. 当前仍存在的问题、风险和未验证事项

- `已知限制` **E06 未解决**：模型用 `customers.total_orders`（预聚合列）当订单总数再做除法，
  得到 2.96 而金标准是 4.20。属于"预聚合列 vs 现算聚合"的表示歧义，本轮规则未覆盖。
- `已知限制` **E07 未解决**：自关联方向错误（`products → order_items` 的 LEFT JOIN + `level=1` 过滤），
  一级分类占比全为 0.0。
- `已知限制` **E08 未解决**：仍然触发 1055。新增的方言规则**明确写了这个反例**，
  但模型同时写错了列名（`order_date`，实际为 `order_time`），说明"指令层"无法覆盖"列名不存在"这类错误。
- `待验证` **单次运行**：34 题只跑了一次，没有重复采样，91.18% 不能当作稳定值。
- `待验证` **D06 归因**：翻转为对，但找不到对应规则，可能是采样波动。
- `待验证` **注释开关能否重开**：`p05b` 显示 on/off 在 12 题子集上无差异，但这是 12 题、不是 34 题；
  且规则 7 的作用正是压制注释越界，理论上现在可以重开注释。需跑 `p05_full` + `SCHEMA_INCLUDE_COMMENT=true` 才能定论。
- `已知限制` **代码未提交**：`src/db/dialects/mysql.py`、`src/modules/sql_gen/prompt.py`、
  `tests/test_prompt_dialect.py` 共 3 文件 +34/−5 行仍在工作区；5 个 run 目录未纳入 Git。
- `风险` **"规则堆叠"效应**：prompt 已到 9 条规则。继续加规则会挤占上下文、稀释指令权重，
  也会让逐字节基准的维护成本上升。下一轮应优先考虑"结构化注入"而不是继续堆自然语言规则。

## 13. 对后续开发的建议

按优先级：

1. **先提交**这三个文件 + 补 `.gitignore` 是否覆盖 `data/eval/runs/`（当前 5 个 run 目录是未跟踪状态，
   需要决定"实验产物进不进 Git"）。
2. **加一条守卫测试**：断言 prompt 文本里的 `LIMIT 500` 与 `sql_exec.executor.DEFAULT_MAX_ROWS` 相等。
   这是当前唯一的隐性耦合，代价极低。
3. **跑重复采样**：`p05_full` 配置连跑 3 次，确认 31/34 的稳定性；同时能顺带判定 D06 是否随机。
4. **验证注释可重开**：`SCHEMA_INCLUDE_COMMENT=true` + 当前规则跑一次全量。若 ≥31/34，
   注释就该重新打开（注释修"事实型"缺陷的能力是已验证的）。
5. **E06/E07/E08 单独归因**：三题都是"同属性多表示"的不同变体（预聚合列、自引用层级、时间列粒度），
   建议按 `docs/关系图统一方案.md` 的 P1 计划一起处理，而不是继续在 prompt 里加第 10、11 条规则。

## 14. 与论文研究内容的关联

- **对应章节/研究问题**：核心章节"多表示歧义（Multi-Representation Ambiguity）的成因与消解"；
  实验章节"知识注入 vs 指令约束的消融对比"。
- **可支撑的技术描述**：本章可以直接支撑三个判断：
  1. 同一概念存在多种物理表示是 NL2SQL 错误的主因之一，可具体到 5 类（数字码/名称对、
     垂直层级、预聚合列、标价 vs 成交价、应付 vs 实付）；
  2. **知识放在"数据层"会反噬**——注释进 Schema 反而使准确率下降 5 题，因为模型会把字段级口径
     当成查询级口径；
  3. 消解必须在"指令层"，且指令层对不同缺陷类型的效果不同：能修"命名型"（`member_level`→
     `member_level_name`，4 题）、能修"输出规范型"（多余列，1 题），但**修不了"列名不存在"**（E08）。
- **还需要的数据/图表**：
  - 消融表（5 行）：`control_nocomment` / `p0_full` / `p05_comment_on` / `p05_comment_off` / `p05_full`；
  - 一张"翻转瀑布图"：25 → 31 逐题分解（A03/B03/B06/B08/C05/D06）；
  - **重复采样**的均值与方差（目前只有单次运行，论文里必须补）；
  - 成本对照（token +13.1%、耗时 27.3s/题）作为"规则堆叠代价"的量化。
- **当前证据是否足以支撑正式论文结论**：**部分不足**。
  单次 34 题、单模型（`qwen3.8-27b`）、单库（business_v2）不足以支撑"指令层优于数据层"的一般性结论；
  只能支撑"在本数据集、本模型上，一次对照实验中成立"。需重复采样 + 至少一个对照模型/对照库。

## 15. 相关证据位置

- **Git**：分支 `feat/relation-graph-p0`，基线 `eebd12b`；本次改动 **未提交**
  （`git status --short`：3 个 ` M` 文件，5 个 `??` 运行目录）
- **单测**：`./.venv/Scripts/python.exe tests/test_prompt_dialect.py` → 通过 33 项，失败 0 项（终端输出，未落盘）
- **评测原始数据**：
  - `data/eval/runs/20261018_p05_full/`（`summary.json` / `records.jsonl` / `run_log.md` / `run_meta.json`）
  - `data/eval/runs/20261018_p05_comment_on|off/`、`data/eval/runs/20261018_p05b_comment_on|off/`
  - 基线：`data/eval/runs/20261018_control_nocomment/`
  - 对照（注释开）：`data/eval/runs/20261018_p0_full/`（20/34）、`20261018_p0_comment/`（1/5）
- **题集与库**：`data/eval/questions.json`（34 题）、`data/sql/business_full.sql`
- **代码**：`src/modules/sql_gen/prompt.py:41-66`、`src/db/dialects/mysql.py:40-52`、
  `src/modules/sql_exec/executor.py:43`、`tests/test_prompt_dialect.py:46-75`
- **图表**：无（翻转瀑布图待生成）
