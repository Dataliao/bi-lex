# bi-lex 前端 · SQL 生成测试台

给 bi-lex 后端（`api.main:app`）用的内部测试界面。不是产品界面，目标只有一个：**看清一次 SQL 生成是怎么成的、怎么坏的**。

## 一个页面，四块证据

| 区域 | 回答的问题 |
|---|---|
| 输入卡 | 直接输入业务问题，没有题库、没有批量回归 |
| 链路条 | 归一化 → 召回 → 结构注入 → Prompt → 生成 → 守卫 → 执行，七环逐个亮灯 |
| 召回结果 | 问题命中了哪些词条 / 取值 / 关系，真正进 Prompt 的又是几条 |
| Prompt 注入内容 | 逐块展开**真正发给模型**的文本与字符占比 |
| 生成的 SQL | 模型原文 + 耗时 / 输入输出 token / 行数 / 修复动作 |
| 执行结果 | 表格（失败时显示错误类型与信息，不静默空表） |
| 历史记录 | 每次调用的耗时与 token，点开可看当时的 SQL 并重跑 |
| 词典卡 | 搜上层有没有条目、候选几条，并**一键构建词典** |

设计取舍：**不看准确率**。题库、金标准、结果集比对属于回归流水线（`tools/`），
混进测试台只会让"这一次跑通没有"这个问题被数字盖住。

## 接口

| 接口 | 用途 |
|---|---|
| `GET /healthz` | 顶栏状态（版本、快照、模型是否配置） |
| `POST /api/eval/diagnose` | 跑一次完整链路，返回召回 / Prompt 分块 / SQL / token / 耗时 |
| `GET /api/traces` | 历史记录（默认 `channels=api,eval,replay,cli`，排除 pytest 的 `test`） |
| `GET /api/lexicon/status` | 词典现状：快照号 / 条目数 / 别名数 / 各状态计数 |
| `POST /api/lexicon/build` | 构建词典（同步）。409 = 已有一次在跑，400 = 还没有画像快照 |

词典为空时召回必然是 0 条，模型只能靠 schema 硬猜 —— 这时页面表现像"模型笨"。
所以词典卡把状态顶在侧栏：`ready=false` 就用警告色标出来，按钮直接可点。

Prompt 分块来自 `engine/pipeline` 记录的**最后一次真实发送内容**：修复重试那一轮会多一段
"上一轮的错误反馈"，所以页面不按字段重拼 —— 重拼就和模型收到的东西对不上了。

## 本地运行

后端必须先起（端口 5055）：

```bash
cd ..
./.venv/Scripts/python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 5055
```

前端：

```bash
npm install
cp .env.example .env     # 后端不在 5055 时改 BI_LEX_API
npm run dev              # http://127.0.0.1:5173
```

开发态所有请求走 Vite 代理，前端代码里**不出现端口**。

## 构建与部署

```bash
npm run verify     # type-check + build
```

产物在 `dist/`。路由用 history 模式，**部署时必须配 rewrite**，否则刷新任意深链都会 404：

```nginx
location / {
    root /path/to/bi-lex/frontend/dist;
    try_files $uri $uri/ /index.html;
}

location /api/ {
    proxy_pass http://127.0.0.1:5055;
    proxy_read_timeout 240s;    # 诊断接口会真实调模型
}
```

后端**不托管页面**（`GET /` 返回 404，已删除旧的 `web/index.html`）：让 Nginx / 静态服务器出 `dist`，
把 `/api` 与 `/healthz` 反代到 FastAPI；若确实要同源，可在网关层把两者收到同一域名下，
后端无需改动（同源时 `APP_CORS_ORIGINS` 可置空）。

## 目录结构

按**功能模块**分包：每个模块自带接口、状态与视图；跨模块复用的东西进 `shared/`。

```
src/
  main.ts                 入口（Pinia / Router / Element Plus / 样式）
  App.vue                 应用外壳：顶栏 + 故障横幅 + RouterView

  shared/                 跨模块复用，不 import 任何 modules/
    api/http.ts           唯一 HTTP 出口（超时三档、错误转人话）
    api/types.ts          与后端契约一一对应，不写"希望后端有"的字段
    types/load.ts         四态类型
    components/StateBlock.vue   四态容器（加载/空/错误/成功）
    components/SqlBlock.vue     SQL 片段展示 + 复制
    components/CopyButton.vue   复制按钮（三处面板共用）
    composables/useCopy.ts      复制交互（剪贴板 → 提示 → 复位）
    utils/format.ts       token / 耗时格式化
    styles/               tokens.css（颜色的唯一来源）+ base.css

  modules/                按功能分包
    health/              api.ts + store.ts + components/HealthIndicator.vue
    workbench/           api.ts + store.ts + WorkbenchView.vue
                         components/{ChainFlow,RecallPanel,PromptPanel,SqlPanel,ResultTable}.vue
                         （ResultTable 只有测试台用，所以留在本模块内）
    history/             api.ts + store.ts + HistoryPanel.vue
    lexicon/             api.ts + store.ts + LexiconPanel.vue
    prefs/               store.ts（UI 偏好，落 localStorage）
    system/              NotFoundView.vue

  router/index.ts         路由表（页面懒加载）
```

模块边界：`workbench` 只以**组合展示组件**的方式用到 `history` / `lexicon` 的面板；
`shared/` 不感知模块；模块之间不共享 store 实例状态。

详细分层与依赖方向见 `../docs/架构与模块边界.md`。

## 与产品需求的有意偏离

| 项 | 结论 | 理由 |
|---|---|---|
| i18n | 不做 | 内部工具，只有中文使用者；加 i18n 只会让每处文案多一层间接 |
| 深色模式 | 不做 | 白天在 IDE 里看，双主题是纯成本 |
| Element Plus 按需引入 | 全量引入 | 内网可接受；换按需要改 4 个插件，收益不抵复杂度 |
| 单元测试 / E2E | 只有截图脚本 | 页面全是对后端的只读展示，验证靠真实跑一次 + 截图留痕 |

## 截图脚本

```bash
node tools/screenshot.mjs                                  # 默认问题，会真实调一次模型
node tools/screenshot.mjs "各一级分类的成交额合计"          # 指定问题
node tools/screenshot.mjs --no-run                         # 只截静态页，不烧 token
```

产物在 `../docs/reviews/`，文件名带日期。768 / 375 两档是在同一次运行上改 viewport 得到的，
不会为了截图再调一次模型。脚本用本机 Chrome（`playwright-core` 不下载浏览器）。

## 已知限制

- `POST /api/eval/diagnose` 每次真实调用模型，10~60 秒，**没有并发保护**，别同时开两个标签页跑。
- 历史记录里只存 SQL、行数、耗时与 token；**召回与 Prompt 不落库**，所以历史详情不还原这两块 ——
  想看就把问题填回输入框重跑一次。
- ResultTable 单次最多展示后端返回的 500 行（执行层上限）。
- **2026-11-08 之前的痕迹没有来源信息**：迁移时统一标 `channel='api'`、`qid=NULL`，
  早期测试记录会混在列表里，新记录的 channel 是准确的。
