# pytest 约定

## 目录分层

| 目录 | 用途 | 默认是否运行 |
|------|------|--------------|
| `tests/unit/` | 纯逻辑，mock 外部依赖 | ✅ `pytest tests/unit` |
| `tests/integration/` | Playwright、在线 API | 需 `--run-playwright` / `--run-online` |

## 命名

- 文件：`test_<module>.py`
- 函数：`test_<behavior>`
- 类（可选）：`Test<Feature>`

## 标记

```python
@pytest.mark.playwright   # 需 Chromium
@pytest.mark.online       # 需外网 / API Key
@pytest.mark.integration
```

## 路径

- `pytest.ini` 已设置 `pythonpath = src`，测试内直接 `from notify... import`
- 引用 fixture 文件时用 `Path(__file__).resolve().parents[N]` 定位 `src/spider/.../fixtures/`

## 迁移说明

原 `src/**/test_*.py` 已迁至 `tests/` 并在原路径留 stub。手动脚本见 [`scripts/README.md`](../../scripts/README.md)。
