# -*- coding: utf-8 -*-
"""定位 getCrawlerInfo 默认实现 F 以及 isCrawlerInfoRequired 的判断依据。"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea\js")
TEXT = (JS / "msfeChunk.js").read_text(encoding="utf-8", errors="replace")

# 从 22000 开始看上下文，找 F 的定义
print("=== msfeChunk.js 区域 18000-24000 ===")
print(TEXT[18000:24000])

print("\n\n=== 搜索 risk 相关标识符 ===")
for m in re.finditer(r"\b(?:var|let|const|function)\s+([A-Za-z_$][\w$]*)\s*=?\s*(?:function)?", TEXT[:60000]):
    pass

for pat in ["riskControl", "RiskControl", "newRisk", "getRisk", "risk", "crawler", "Crawler"]:
    hits = [m.start() for m in re.finditer(pat, TEXT)]
    if hits:
        print(f"\n{pat}: {len(hits)} 次, 前几个位置 {hits[:8]}")
