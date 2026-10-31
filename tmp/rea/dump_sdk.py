# -*- coding: utf-8 -*-
"""完整提取 0JBe 模块（risk SDK）源码。"""
from __future__ import annotations

from pathlib import Path

JS = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea\js")
TEXT = (JS / "msfeChunk.js").read_text(encoding="utf-8", errors="replace")

start = TEXT.find('"0JBe":function')
print("module start:", start)
if start > 0:
    # 找模块结束（下一个 "XXXX":function 或 合理长度）
    chunk = TEXT[start:start + 6000]
    print(chunk)
