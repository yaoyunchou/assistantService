---
description: 测试约定 — pytest 目录、标记与运行命令
alwaysApply: false
globs: tests/**/*.py
---

# 测试约定

- 单元测试写在 `tests/unit/`，不得在 `src/` 新增 `test_*.py`
- 日常与 CI：`pytest tests/unit -q`
- Playwright：`pytest tests/integration --run-playwright`
- 在线 API：`pytest --run-online -m online`
- 详见 `docs/testing/README.md`
