# 废弃文档登记

| 文档 | 废弃日期 | 原因 | 替代 |
|------|----------|------|------|
| `PROJECT_DOCUMENTATION.md` | 2026-09-16 | JNSpider 1.x 内容，与如意助手 2.0 不符 | [README.md](../README.md)、[architecture/project.md](architecture/project.md) |
| `docs/project/project.md` | — | 已复制到 `architecture/project.md`，原路径保留兼容 | [architecture/project.md](architecture/project.md) |

## 策略

- 废弃文档不直接删除，原文移入 `docs/_archive/` 或在原路径留 stub 重定向。
- 新功能文档写入 `docs/modules/` 或对应专题目录，并在 [docs/README.md](README.md) 登记。
