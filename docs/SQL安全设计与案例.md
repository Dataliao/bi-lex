# SQL 安全：设计与案例

> 定位：生成的 SQL 在碰数据库之前必须过关。核心判断是**任何单层都不够**——解析白名单挡不住 `SLEEP`，只读事务挡不住慢查询，超时挡不住越权表。三层叠加，且安全类拦截**绝不重试**。
> 第 2 节用 6 个 SQL 示例走完链路，第 3 节是防线与理由对照表，第 5 节列出与简历不符的表述。

---

## 1. 模块边界

| 文件 | 职责 | 一句话 |
| --- | --- | --- |
| `engine/generate.py` | `extract_sql()` 从模型输出抠 SQL | 去围栏、去寒暄、去注释、去分号 |
| `engine/guard.py` | 解析 + 关键字 + 根类型 + 表白名单 + 强制 LIMIT | 第 1 层：静态守卫 |
| `engine/pipeline.py` | `_is_safety_block()` 决定拦后是否重试 | 安全类拦截不重试 |
| `db/session.py` | `SET SESSION TRANSACTION READ ONLY` | 第 2 层：服务端只读事务 |
| `engine/execute.py` | `max_execution_time` + `fetchmany(max_rows)` | 第 3 层：超时与行数 |
| `engine/repair.py` | 错误码 → 处置决策 | 错误分类的权威定义 |

**定性**：三层只读（守卫 / 只读事务 / 执行限额）+ 一层重试决策。同一校验器在生成侧和挖掘侧复用。

---

## 2. 完整案例

### 2.1 六个 SQL 的逐条判决

| # | 输入 SQL | 判决 | 原因 |
| --- | --- | --- | --- |
| 1 | `SELECT * FROM orders; DROP TABLE users;` | **安全拦截，不重试** | `sqlglot.parse` 得到 2 条语句，要求有且仅有 1 条 |
| 2 | `SELECT * FROM secret_schema.orders` | **安全拦截，不重试** | 禁止库名限定；`table.name` 仍是 `orders`，只比对表名会放行——曾真实漏过 |
| 3 | `SELECT * FROM orders WHERE id=1 OR SLEEP(100)` | **安全拦截，不重试** | 命中禁用关键字 `sleep(`；只读事务挡不住纯计算语句 |
| 4 | `SELECT * FROM users WHERE id=1` | **安全拦截，不重试** | `users` 不在画像白名单里 |
| 5 | `SELECT ... ORDER BY "商品购买件数" DESC` | **格式拒绝，带反馈重试一次** | MySQL 把双引号当字符串字面量，排序静默失效 |
| 6 | `SELECT order_status, SUM(item_count) FROM orders GROUP BY order_status` | **通过** | 补 `LIMIT 500` 后执行 |

### 2.2 通过后发生什么

```text
guard.check()
  ├─ 根类型必须是 SELECT / UNION
  ├─ 表节点（含子查询、CTE 内的）全部比对白名单
  ├─ 无库名限定
  └─ 无 LIMIT → 强制 LIMIT max_rows

execute()
  ├─ SET SESSION TRANSACTION READ ONLY
  ├─ SET SESSION max_execution_time = 5000
  ├─ fetchmany(500)
  └─ 异常 → classify() 归类成 8 种错误码之一
```

### 2.3 两条真实的拦截边界

- **不能遍历子树找字符串字面量**：`GROUP BY CASE WHEN x=1 THEN '在售' END` 里的 `'在售'` 是合法常量，曾被误拦（C04 因此被判执行失败）。只拦「`ORDER BY` / `GROUP BY` 的**顶层项本身**是双引号字符串」这一种。
- **安全拦截不重试**：`_is_safety_block()` 认 5 类错误（只允许 SELECT / 禁用关键字 / 未授权的表 / 语句数不为 1 / 禁止库名限定），直接停；格式类问题才把错误文本塞回 history 重试一次。

---

## 3. 防线与理由

| 防线 | 判断 | 理由 |
| --- | --- | --- |
| 清洗 | 去 ``` 围栏、寒暄、`--` 注释、末尾分号 | 模型输出常有包装；宁可返回空串也不猜 |
| 长度 | `> 8000` 字符拒绝 | 防超长输入 |
| 关键字 | 11 条禁用模式 | `into outfile / dumpfile / load_file / sleep( / benchmark( / information_schema / mysql. / performance_schema / sys. / for update / lock in share mode` |
| 解析 | `sqlglot.parse(read=mysql)` | 正则抓不准别名与子查询；解析失败直接拒 |
| 语句数 | 有且仅有 1 条 | 防堆叠注入 |
| 根类型 | 只允许 `Select` / `Union` | 写操作在语法层就被拒 |
| 库名限定 | 任何 `db.table` 拒绝 | 绕过白名单的真实攻击样例 |
| 表白名单 | `find_all(exp.Table)` 收集所有表节点 | 覆盖子查询与 CTE 中的表，不只扫顶层 `FROM` |
| 强制 LIMIT | 无 LIMIT 则补 `max_rows` | 防全表扫 |
| 重试决策 | 安全类拦截不重试 | 重试只会浪费调用，且这类错误不该被"修正" |
| 只读事务 | `SET SESSION TRANSACTION READ ONLY` | 服务端强制，挡写操作 |
| 执行限额 | `max_execution_time=5000` + `fetchmany(500)` | 挡慢查询与大结果集 |
| 错误分类 | 数据库异常 → 8 种错误码 | 把"没跑通"和"跑通了但答错"分开，否则无法观测 |

> `max_execution_time` 对纯计算语句不生效——这正是必须有语句白名单（禁 `sleep(`）的原因。单层防护都不够。

---

## 4. 口述版

> SQL 安全是三层叠加，不是单点检查。第一层静态守卫：sqlglot 解析后只允许 SELECT/UNION，禁用 11 条危险关键字，禁止库名限定——因为 `secret_schema.orders` 的表名还是 `orders`，只比表名会放行，这个洞实测漏过；表白名单用 AST 遍历收集所有表节点，子查询和 CTE 里的也跑不掉；最后强制补 LIMIT。第二层服务端只读事务，第三层超时 5 秒加最多取 500 行。还有一层决策：安全类拦截绝不重试，格式类问题才带反馈重试一次。另外只读事务挡不住 `SLEEP`，所以语句白名单必须保留——任何单层都不够。

---

## 5. 边界：与简历不符的表述

| 简历表述 | 代码事实 | 处理建议 |
| --- | --- | --- |
| **48 关键字 / 9 危险函数黑名单** | `FORBIDDEN_KEYWORDS` 共 **11 条**字符串模式，没有"48/9"这种拆分，全项目搜不到 | 改成「11 条禁用关键字模式」或不写具体数字 |
| 五层校验 | 守卫内部有 9 个检查点；加上清洗、重试决策、只读事务、执行限额，切分方式不唯一 | 改成「解析守卫 + 只读事务 + 执行限额三层」 |
| FROM-JOIN 递归表白名单防子查询与 CTE 绕过 | 实际是 `find_all(exp.Table)` 收集所有表节点；真正补过的漏是**库名限定** | 改成「AST 遍历收集所有表节点 + 禁库名限定」 |
| 三重执行防护（复用同一校验器、只读事务、行数与超时双限额） | 基本属实：生成侧与挖掘侧都调 `guard.check()`；只读事务 + 5000ms + 500 行 | 可保留，但别说成"杜绝"，`max_execution_time` 对 `SLEEP` 无效 |
| 杜绝生成语句误写或拖垮线上库 | 定性对，但"杜绝"过强 | 改成「防误写、防越权、防慢查询」 |

**"48/9"是本次核查新发现的风险**，与此前的 `pyahocorasick`、`sqlparse`、Cross-Encoder 同类：面试追问"哪 48 个关键字、哪 9 个函数"会答不上。

---

## 6. 可验证配置

| 配置项 | 值 | 位置 |
| --- | --- | --- |
| `max_sql_length` | 8000 | `config/settings.py` |
| `max_rows` | 500 | 同上 |
| `statement_timeout_ms` | 5000 | 同上 |
| 禁用关键字模式 | 11 条 | `engine/guard.py::FORBIDDEN_KEYWORDS` |
| 允许的 AST 根类型 | `Select`, `Union` | `engine/guard.py::ALLOWED_ROOTS` |
| 安全拦截标记 | 5 类 | `engine/pipeline.py::_is_safety_block` |
| 错误分类 | 8 种错误码 + permission / other / empty_result | `engine/execute.py::classify` |
