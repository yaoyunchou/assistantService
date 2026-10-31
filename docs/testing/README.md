# 测试指南

## 目录结构

```
tests/
├── conftest.py           # 全局 fixture（去重重置、marker skip）
├── unit/                 # 纯逻辑，默认 CI / 日常跑这部分
│   ├── notify/
│   ├── feishu/
│   ├── ai/
│   ├── goofish/
│   └── integrations/
└── integration/        # Playwright / 在线 API（需显式 flag）
    ├── goofish/
    ├── pinduoduo/
    └── ai/
```

原 `src/**/test_*.py` 已迁入并在原路径留 stub；手动脚本见 [`scripts/README.md`](../../scripts/README.md)。

> **注意**：请勿裸跑 `pytest`（会收集 integration 目录）。日常请用 `pytest tests/unit -q`。

## 环境准备

```bash
pip install -r requirements-dev.txt
```

## 常用命令

```bash
# 仅单元测试（推荐日常 / CI）
pytest tests/unit -q

# Playwright 集成测试
pytest tests/integration --run-playwright -q

# 在线 API（需 BANANA_AI_AK）
pytest --run-online -m online

# 飞书联调（若已添加 live_feishu 用例）
pytest --run-live-feishu -m live_feishu
```

## 标记说明

| 标记 | 含义 | 启用方式 |
|------|------|----------|
| `online` | 需要外网或真实 API Key | `--run-online` |
| `playwright` | 需要 Playwright Chromium | `--run-playwright` |
| `integration` | 集成测试，较慢 | `--run-integration` |
| `live_feishu` | 需要飞书应用凭证 | `--run-live-feishu` |

## 当前覆盖（P0）

| 模块 | 测试文件 |
|------|----------|
| `notify/dedup` | `tests/unit/notify/test_dedup.py` |
| `notify/filter` | `tests/unit/notify/test_filter.py` |
| `notify/event` | `tests/unit/notify/test_event.py` |
| `feishu/webhook/notify` | `tests/unit/feishu/test_webhook_notify.py` |
| `feishu/contact_lookup` | `tests/unit/feishu/test_contact_lookup.py` |
| `ai/banana_client` | `tests/unit/ai/test_banana_client_offline.py` |
| `goofish/item_list` | `tests/unit/goofish/test_item_list_mtop.py` |
| `integrations/nest_client` | `tests/unit/integrations/test_nest_client.py` |

详见 [pytest-conventions.md](pytest-conventions.md)、[coverage-priority.md](coverage-priority.md)。
