# 如意助手（assistantService）— 回溯性产品需求文档

> **文档类型**：回溯性 PRD（基于已实现功能反推）  
> **撰写日期**：2026-09-16  
> **项目版本**：2.0.0  
> **状态**：已开发完成

---

## 1. 项目信息

| 字段 | 内容 |
|------|------|
| **Language** | 中文 |
| **Programming Language** | Python 3.10+；后端 Flask；前端 HTML + CSS + Vanilla JS（无前端构建工具） |
| **Project Name** | `assistant_service`（仓库名 `assistantService`，产品名「如意助手」） |
| **运行平台** | Windows 10/11 桌面版（主）；macOS / Linux Web 控制版（次） |
| **打包形态** | PyInstaller onedir → `dist/如意助手/如意助手.exe` |
| **原始需求复述** | 为电商运营人员提供一款 **Windows 桌面私人助手**，在本地常驻运行、低资源占用，通过 Playwright 自动化各电商平台后台操作，并将订单/库存/商品等数据同步至飞书多维表格；同时支持 AI 问答与浏览器 Agent、远程 Socket.IO 调度、定时任务与飞书通知，实现「一人值守、多平台协同」的自动化运营工作台。 |

### 1.1 技术栈摘要

| 层次 | 技术 |
|------|------|
| 桌面壳 | pywebview（原生窗口）、pystray（系统托盘）、开机自启（Windows 注册表） |
| 后端 | Flask + Blueprint + flasgger（Swagger `/api/docs`） |
| 浏览器自动化 | Playwright（Chromium）+ playwright-stealth；BrowserPool 单线程串行 |
| AI | OpenAI 兼容 LLM（`src/ai/client.py`）；Cursor SDK Agent + Playwright MCP |
| 定时任务 | APScheduler + croniter |
| 远程通信 | Socket.IO 客户端（对接 Nest CMS）；`assistant_http` 代理调用 |
| 通知 | 统一 `notify` 模块（飞书私聊 + Webhook，含去重与过滤） |
| 配置 | `.env` + `app_config.toml` + `module_config.json/toml` |

### 1.2 核心功能模块（已实现）

| 模块 | 说明 |
|------|------|
| 拼多多 ERP | 登录管理、ERP 全部订单同步、待审核/入库、待发货打印并发货、已发货今日打印单查询、库存飞书同步、售后/预售订单 |
| 闲鱼 | Excel 队列发布、在线商品管理（上下架/改价/删除）、mtop 直调 + DOM 兜底 |
| 淘宝 | 以图发品全链路自动上架 |
| 1688 | 待收货订单提取 + 飞书同步 + 详情补全 |
| 途强 | iot.tqiot.com 自动登录 + 最近 30 天记录 |
| 安特限时秒杀 | 商品采集入库（MySQL）、预售抢购（开售前加购/到点结算） |
| AI 智能助手 | 问答模式 + Agent 浏览器控制模式 |
| 飞书集成 | 多维表格 CRUD、私聊、Webhook 卡片、@ 用户 |
| Socket.IO | 远程连接管理、`assistant_http` 本机 API 代理 |
| 定时任务 | ERP 同步、库存同步、1688 补详情、安特预售等 |
| 脚本执行器 | 本地 Python 脚本执行 |
| 快递查询 | 已实现但默认禁用 |
| 系统能力 | 资源监控、模块启停、浏览器状态页、设置页、Swagger API |

---

## 2. 产品定义

### 2.1 Product Goals（产品目标）

1. **降低电商运营重复劳动**：将拼多多 ERP、闲鱼、淘宝、1688、途强、安特等平台的登录、抓取、上架、审核、发货等高频操作自动化，减少人工值守与跨平台切换成本。
2. **打通「平台数据 → 飞书协作」闭环**：订单、库存、物流、售后等数据自动写入飞书多维表格，并通过私聊/Webhook 推送执行结果与异常（如登录失效、二维码待扫），支撑团队协作与可追溯。
3. **本地常驻、可远程调度**：以 Windows 桌面助手形态低占用后台运行，配合 Socket.IO 与定时任务，支持本机操作与 Nest 远端触发，满足「办公室电脑即自动化节点」的部署模式。

### 2.2 User Stories（用户故事）

1. **As a** 拼多多运营人员，**I want** 定时将 ERP 全部订单表同步到飞书多维表格，并在登录失效时收到飞书提醒与二维码，**so that** 我无需每天手动导出订单，且能及时完成重新登录。
2. **As a** 仓储/库存管理员，**I want** 系统根据 ERP 飞书表自动补建库存信息表与扣减日志表记录，并按商品名称智能匹配库存关联，**so that** 出库、退货与库存扣减保持一致，减少手工对账。
3. **As a** 多平台电商运营，**I want** 在助手内完成闲鱼商品发布与管理、淘宝以图发品上架，**so that** 我可以在同一桌面应用中处理不同平台的上架与维护，而不必在各平台后台反复操作。
4. **As a** 系统管理员/开发者，**I want** 通过 Web 界面管理定时任务、Socket.IO 连接与模块配置，并可通过 REST API / `assistant_http` 远程触发本机操作，**so that** 自动化流程可编排、可监控、可集成到 Nest CMS。
5. **As a** 运营人员遇到验证码或复杂页面障碍时，**I want** 使用 AI 助手（问答或 Agent 浏览器控制）分析数据或接管当前浏览器会话，**so that** 自动化任务在异常场景下仍可继续或快速获得处理建议。

---

## 3. 技术规范

### 3.1 Requirements Pool（需求池）

#### P0 — Must Have（核心已实现能力）

| ID | 需求 | 验收标准（已实现） |
|----|------|-------------------|
| P0-01 | Windows 桌面常驻运行 | 启动后显示系统托盘；支持 pywebview 原生窗口；关闭窗口隐藏到托盘而非退出 |
| P0-02 | Flask Web 控制台 | 侧栏导航展示已注册工具；首页仪表盘；设置页可修改 headless/port 等 |
| P0-03 | Playwright 浏览器池 | BrowserPool 单线程串行；持久化 Context 保持登录态；各爬虫模块通过 `execute()` 调用 |
| P0-04 | 拼多多登录与状态管理 | 扫码登录、Cookie 持久化、状态 API、登录失效飞书通知 |
| P0-05 | 拼多多 ERP 订单同步 | 注入 JS 抓取全部订单表 → 按平台订单号增量写入飞书；独立页面 `/pdd-erp-order-sync` |
| P0-06 | 拼多多 ERP 待审核 | `/tools/pinduoduo` 加载待审核列表；SQLite 存储；支持提交审核；二维码刷新/重登 |
| P0-07 | 拼多多待发货打印并发货 | `/pdd-erp-delivering-print` 一键打印并发货；成功后自动同步今日已打印单 |
| P0-08 | 拼多多库存飞书同步 | 纯 API 任务：ERP 表 → 库存信息表 + 扣减日志表；支持 AI/规则匹配库存关联 |
| P0-09 | 飞书通知与多维表格 | FeishuClient / FeishuTableClient；私聊摘要；Webhook 卡片；统一 `notify` 模块 |
| P0-10 | 定时任务 APScheduler | 任务 CRUD 页面；种子合并；ERP 每日 12:00/18:00 同步；执行后飞书私聊摘要 |
| P0-11 | Socket.IO 客户端 | 连接 Nest；监听 `forward`；`assistant_http` 代理本机 HTTP 并回包 |
| P0-12 | PyInstaller 打包 | onedir 输出；`.env` / `app_config.toml` / JS 脚本 / 定时任务种子随包分发 |
| P0-13 | 安全路径与日志 | `path_helper` 用户数据目录；按天轮转 `app_*.log` / `task_*.log` |

#### P1 — Should Have（重要扩展能力，已实现）

| ID | 需求 | 验收标准（已实现） |
|----|------|-------------------|
| P1-01 | 闲鱼发布与管理 | `/tools/goofish` 队列发布；`/goofish/items` 在线管理；mtop 直调 + 接口探测 |
| P1-02 | 淘宝以图发品 | `/tools/taobao`；CLI + API；Excel 数据源；步骤日志与失败截图 |
| P1-03 | 1688 订单提取 | 列表提取 + 详情补全 + 飞书同步；定时任务每小时限流补详情 |
| P1-04 | 途强助手 | 账号密码自动登录；最近 30 天记录获取与缓存 |
| P1-05 | 安特限时秒杀 | 商品采集入库 MySQL；`/antexiadan/presale-rush` 预售抢购；登录门禁 |
| P1-06 | AI 智能助手 | `/tools/ai_assistant`；`/api/ai/ask|run|run-stream`；会话持久化；Playwright MCP |
| P1-07 | 统一通知模块 | `notify` 事件模型；渠道过滤与去重；登录二维码 Webhook @ 用户 |
| P1-08 | 模块配置与资源监控 | `module_config` 启停 logistics/script_executor 等；首页资源占用展示 |
| P1-09 | Swagger API 文档 | `GET /api/docs` 交互式文档 |
| P1-10 | 开发模式热重载 | `src/dev.py` 独立端口启动 |
| P1-11 | Mac/Linux Web 版 | `src/web.py` 无托盘/pywebview；`PORT` 可配置 |
| P1-12 | 电商扩展页面 | 售后、预售、发货打印等独立路由（`/ecommerce/*`、`/pdd-erp-*`） |

#### P2 — Nice to Have（已实现或部分实现）

| ID | 需求 | 状态说明 |
|----|------|---------|
| P2-01 | 快递查询（快递100/百度） | 已实现，默认 `logistics.enabled = false` |
| P2-02 | 脚本执行器 | 已实现，支持参数传递与结果返回 |
| P2-03 | 飞书测试页 | `/feishu-test` 支持消息/Webhook/@ 用户解析测试 |
| P2-04 | 浏览器状态监控页 | `/browser-status` |
| P2-05 | 开机自启 | Windows 注册表；`GET/POST/DELETE /startup` |
| P2-06 | 单实例锁 | 防止重复运行 |
| P2-07 | 浏览器空闲超时设计 | 配置项存在，自动关闭浏览器待完善 |
| P2-08 | 工作流引擎规划 | `docs/next/workflow-engine-plan.md` 仅为规划文档，未实现 |

### 3.2 UI Design Draft（界面与功能概要）

#### 3.2.1 整体布局

- **基础框架**：`base.html` — 左侧固定导航栏 + 右侧内容区；导航项由 `ToolManager.get_tools_info()` 动态生成。
- **首页**（`/`）：工具卡片列表、资源监控（CPU/内存）、快捷入口。
- **设置页**（`/settings`）：服务端口、headless、托盘、定时任务开关等。
- **定时任务**（`/scheduler`、`/scheduler/add`）：任务列表、新增/编辑、手动执行、暂停/恢复、执行日志。

#### 3.2.2 核心业务页面

| 页面路径 | 功能概要 |
|----------|----------|
| `/tools/pinduoduo` | 登录状态、二维码登录/刷新、待审核订单列表、提交审核、飞书审核表联动 |
| `/pdd-erp-order-sync` | ERP 全部订单手动同步；可覆盖飞书 table_id；登录拦截时展示二维码 |
| `/pdd-erp-delivering-print` | 待发货列表；一键打印并发货；结果区展示今日已打印单同步摘要 |
| `/pdd-erp-after-sale` | 售后订单相关操作 |
| `/tools/goofish` | 待发布队列、单条/下一条发布、登录态检测 |
| `/goofish/items` | 在线商品列表、上下架、改价改描述、删除（二次确认）、接口探测 |
| `/tools/taobao` | 待上架列表、登录检测、按关键词/下一条发布 |
| `/tools/order_1688` | 订单提取、列表展示、飞书同步、补详情 |
| `/tools/tu` | 途强执行状态、一键获取 30 天记录 |
| `/tools/ai_assistant` | 聊天 UI；问答/Agent 模式切换；SSE 流式输出；会话管理 |
| `/tools/script_executor` | 脚本选择与执行 |
| `/antexiadan/seckill` | 限时秒杀商品采集 |
| `/antexiadan/presale-rush` | 预售抢购（加购/结算阶段） |
| `/websocket` | Socket.IO 连接状态、配置保存、forward 事件查看 |
| `/feishu-test` | 飞书消息/Webhook/登录加急 @ 用户测试 |
| `/browser-status` | 浏览器池状态与实例信息 |

#### 3.2.3 关键交互模式

1. **登录门禁**：各平台模块执行前检测登录态；失效时返回二维码 + 触发飞书通知（私聊/Webhook）。
2. **长任务反馈**：前端轮询或等待 API 返回；结果区展示成功/失败摘要；日志写入 `logs/`。
3. **浏览器独占**：闲鱼等长任务占用 BrowserPool，需与 ERP 定时同步错峰。
4. **托盘操作**：双击打开界面；右键菜单「打开界面 / 退出」。

### 3.3 Open Questions（待确认问题）

| # | 问题 | 影响范围 | 建议确认方 |
|---|------|----------|-----------|
| Q1 | `docs/PROJECT_DOCUMENTATION.md` 仍标注 JNSpider v1.0.15，是否正式废弃并以 README + `docs/project/project.md` 为准？ | 文档一致性 | 项目负责人 |
| Q2 | 飞书多维表格默认 `table_id` / `app_token` 是否因租户/店铺不同需要按环境拆分配置模板？ | 部署与多实例 | 运营 + 运维 |
| Q3 | 库存同步默认 `enabled: false`，生产环境启用策略与 cron 频率是否已标准化？ | 定时任务 | 仓储负责人 |
| Q4 | Socket.IO `assistantKey` 多助手并存时的命名规范与 Nest 路由规则是否已文档化？ | 远程调度 | 后端/Nest 团队 |
| Q5 | AI 模块依赖 `NEST_DEVICE_KEY` / `CURSOR_API_KEY` 等密钥，生产打包环境的密钥分发与轮换流程？ | 安全合规 | 运维 |
| Q6 | 快递查询模块是否永久禁用，还是保留为可选插件？ | 模块配置 | 产品负责人 |
| Q7 | Mac/Linux Web 版是否为正式支持形态，还是仅开发调试用途？ | 平台策略 | 产品负责人 |
| Q8 | 安特预售抢购「支付页人工确认」环节的标准操作 SOP 是否需单独运维文档？ | 安特模块 | 运营 |
| Q9 | BrowserPool 单 Page 串行是否为长期架构约束？闲鱼/拼多多并发需求是否存在？ | 架构演进 | 架构师 |
| Q10 | `workflow-engine-plan` 是否纳入下一版本路线图，还是维持现状？ | 产品规划 | 产品负责人 |

---

## 4. 非功能需求（已实现基线）

| 类别 | 要求 | 当前实现 |
|------|------|----------|
| 性能 | 空闲内存 < 200MB（目标） | README 声明；Playwright 常驻会更高 |
| 可用性 | 本地 HTTP 127.0.0.1；单实例 | 已实现 |
| 可维护性 | 模块化工具注册、Blueprint 路由、变更日志 `docs/changelog/log.md` | 已实现 |
| 可观测性 | 按天日志、定时任务执行摘要、飞书通知 | 已实现 |
| 安全 | API 默认无认证（本地回环） | 已知限制；外网暴露需额外加固 |
| 兼容性 | Windows 10/11 64 位 | 主平台；次平台 Web 版 |

---

## 5. 文档缺口清单

以下为当前缺失或需更新的文档类型，供后续文档体系建设参考。

| 优先级 | 文档类型 | 现状 | 建议动作 |
|--------|----------|------|----------|
| **高** | 产品需求文档（PRD） | 本文档为首份回溯性 PRD | 随重大功能变更增量更新 |
| **高** | 文档总索引 / 导航 | `docs/` 下 38+ 文件无统一索引 | 新增 `docs/README.md` 或 `docs/INDEX.md` |
| **高** | 主开发文档 | `PROJECT_DOCUMENTATION.md` 过时（JNSpider v1.0.15） | 废弃或重写，与 README 对齐 |
| **高** | API 完整参考 | 分散在 Swagger、README、各模块 md | 汇总为 `docs/api/` 或强化 Swagger 描述 |
| **中** | 部署与运维手册 | 打包说明分散在 README、`配置说明.md` | 合并为 `docs/ops/deployment-runbook.md` |
| **中** | 环境变量权威清单 | `project.md` 附录 B 与 `.env.example` 可能不一致 | 以 `.env.example` 为源自动生成或人工对齐 |
| **中** | 飞书表结构说明 | 分散在代码注释与各业务 md | 统一 `docs/feishu/schema.md`（表 ID、字段映射） |
| **中** | 通知模块规范 | `notify` 模块较新，无独立文档 | 补充 `docs/notify.md`（事件类型、渠道、去重规则） |
| **中** | Socket.IO / assistant_http | 有 `websocket-api.md`、`socketio-assistant-http.md` | 合并索引并补充多助手部署示例 |
| **中** | 拼多多 ERP 远程 API | 有 `pinduoduo-erp-remote-api.md` | 与 Nest 联调记录、JWT 样例保持更新 |
| **低** | 用户操作手册 | 无面向运营的非技术手册 | 按页面输出截图版 SOP（拼多多/闲鱼/淘宝） |
| **低** | 测试用例文档 | 仅闲鱼有单元测试说明 | 补充核心 API 与定时任务测试清单 |
| **低** | 版本发布说明 | 仅有 `docs/changelog/log.md` 变更流水 | 按 version/tag 整理 Release Notes |
| **低** | 架构决策记录（ADR） | 无正式 ADR | 对 BrowserPool 单线程、配置分散等记录决策 |
| **规划** | 工作流引擎 | `docs/next/workflow-engine-plan.md` | 立项后再写详细 PRD/设计 |

### 已有但需持续维护的专题文档

- `docs/project/project.md` — 架构梳理（2026-04-10），需随新模块（notify、ERP 审核/发货、AI）增补
- `docs/guides/开发指南.md`、`docs/guides/配置说明.md` — 开发向，保持与 `app_config.toml` 同步
- `docs/modules/goofish/`、`docs/modules/taobao/`、`docs/modules/webauto-scripts/` — 模块专项文档
- `docs/changelog/log.md` — 变更日志 canonical

---

**文档结束**
