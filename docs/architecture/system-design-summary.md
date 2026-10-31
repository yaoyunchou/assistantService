# 如意助手 — 系统架构摘要

> 一页速览。完整细节见 [project.md](project.md) 与 [prd/如意助手-PRD.md](../prd/如意助手-PRD.md)。

## 产品定位

Windows 桌面私人助手：本地常驻 Flask 服务 + Playwright 浏览器自动化 + 飞书协作，支撑拼多多/闲鱼/淘宝/1688 等电商运营自动化。

## 运行时拓扑

```
主线程 (main.py)
  ├── 系统托盘 (pystray)
  ├── 原生窗口 (pywebview)
  └── Flask 守护线程
        ├── HTTP API + Web 页面
        ├── BrowserPool（Playwright 单线程串行）
        ├── ToolManager（模块化工具注册）
        ├── APScheduler（定时任务）
        └── Socket.IO 客户端（Nest 远程调度）
```

## 模块矩阵（摘要）

| 模块 | 浏览器 | 默认启用 |
|------|:------:|:--------:|
| 拼多多 ERP / 审核 / 发货 | 是 | 是 |
| 闲鱼 / 淘宝 / 1688 | 是 | 是 |
| 途强 / 安特秒杀 | 是 | 是 |
| 飞书通知 / 多维表格 | 否 | 是 |
| AI 助手 | 可选 | 是 |
| 快递查询 | 是 | 否 |

## 配置双轨

- **`.env`**：密钥、Webhook、飞书 app、Nest 连接等（见 `.env.example`）
- **`app_config.toml`**：端口、headless、模块开关、定时任务种子合并

## 通知链路

```
业务代码 → notify 事件 (NotifyEvent)
         → filter（AI 过滤，ERROR/URGENT/login_qr 不过滤）
         → dedup（登录二维码 Webhook 冷却）
         → channels：feishu_webhook / feishu_dm
```

## 外部集成

- **飞书**：多维表格 CRUD、私聊、Webhook 卡片、@ 用户（`contact_lookup`）
- **Nest CMS**：Socket.IO `forward` + `assistant_http` 代理本机 API
- **电商平台**：Playwright 注入 JS + 页面自动化

## 扩展新模块 Checklist

1. `src/spider/<module>/` 实现客户端
2. `src/tools/<module>_tool.py` 注册 Web UI
3. `src/api/routes/<module>_routes.py` 暴露 API
4. `src/web/templates/tools/` 添加页面
5. 在 `docs/changelog/log.md` 与模块文档中记录

## 测试

- 单元测试：`tests/unit/`（notify、feishu webhook 等纯逻辑）
- 集成测试：`tests/integration/`（Playwright、在线 API，默认 skip）
- 命令：`pytest tests/unit -q`

详见 [testing/README.md](../testing/README.md)。
