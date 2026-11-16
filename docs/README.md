# 如意助手 — 文档中心

> 最后更新：2026-09-16

## 从哪里开始读

| 你是… | 推荐阅读顺序 |
|--------|----------------|
| 新同事 / 接手项目 | [PRD](prd/如意助手-PRD.md) → [架构摘要](architecture/system-design-summary.md) → [完整架构](architecture/project.md) → 根 [README](../README.md) |
| 开发功能 | [开发指南](开发指南.md) → [配置说明](配置说明.md) → 对应模块文档 |
| 运维部署 | 根 README「打包部署」→ [配置说明](配置说明.md) → [runbooks](runbooks/) |
| 写测试 | [testing/README.md](testing/README.md) |

## 目录结构

```
docs/
├── README.md                 # 本文件（文档索引）
├── DEPRECATED.md             # 废弃文档说明
├── prd/                      # 产品需求
│   └── 如意助手-PRD.md
├── architecture/             # 架构与设计
│   ├── project.md            # 主架构文档
│   ├── system-design-summary.md
│   └── 文档与测试体系规划.md
├── testing/                  # 测试约定
├── changelog/
│   └── log.md                # ★ 变更日志（canonical）
├── modules/                  # 按业务模块归档（见 modules/README.md）
├── guides/                   # 开发/配置指南
├── runbooks/                 # 运维手册
├── prd/next/                 # 未落地规划
├── project/                  # 旧路径 stub → architecture/
└── _archive/                 # 只读历史归档
```

## 核心文档

| 文档 | 说明 |
|------|------|
| [prd/如意助手-PRD.md](prd/如意助手-PRD.md) | 回溯性产品需求文档 |
| [architecture/project.md](architecture/project.md) | 架构、模块、API、配置体系 |
| [architecture/system-design-summary.md](architecture/system-design-summary.md) | 一页架构速览 |
| [architecture/文档与测试体系规划.md](architecture/文档与测试体系规划.md) | 文档/测试整理方案 |
| [testing/README.md](testing/README.md) | 如何运行 pytest |
| [changelog/log.md](changelog/log.md) | 日常变更记录 |
| [guides/GIT工作流.md](guides/GIT工作流.md) | ★ 分支模型、提交约定、哪些文件不该进版本库 |

## 业务模块文档

| 模块 | 文档 |
|------|------|
| 拼多多 ERP | [modules/pinduoduo/](modules/pinduoduo/) |
| 闲鱼 | [modules/goofish/](modules/goofish/) |
| 淘宝 | [modules/taobao/](modules/taobao/) |
| 1688 | [modules/order-1688/](modules/order-1688/) |
| 飞书 | [modules/feishu/](modules/feishu/) |
| WebSocket | [modules/websocket/](modules/websocket/) |
| 浏览器池 | [modules/browser-pool/](modules/browser-pool/) |
| 定时任务 | [modules/scheduler/](modules/scheduler/) |
| AI | [modules/ai/](modules/ai/) |
| WebAuto 脚本 | [modules/webauto-scripts/](modules/webauto-scripts/) |

## 规划与归档

- [prd/next/](prd/next/) — 工作流引擎等待立项规划
- [_archive/](_archive/) — JNSpider 等历史文档
