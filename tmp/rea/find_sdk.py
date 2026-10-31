# -*- coding: utf-8 -*-
"""确定 risk SDK 的模块来源（M = r("0JBe")）与 fbeZ 模块。"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea\js")
TEXT = (JS / "msfeChunk.js").read_text(encoding="utf-8", errors="replace")

print("=== 47984 附近（Crawler 第二次出现）===")
print(TEXT[47500:49000])

print("\n\n=== 搜索 0JBe 模块定义 ===")
for m in re.finditer(r'0JBe', TEXT):
    s = max(0, m.start() - 200)
    print(f"\n@{m.start()}: ...{TEXT[s:m.end()+200]}...")
