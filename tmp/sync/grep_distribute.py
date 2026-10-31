# -*- coding: utf-8 -*-
"""在 ERP 前端 JS 里搜「多店铺铺货 / 铺货」相关接口路径。"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea\js")

KEYS = ["铺货", "distribute", "Distribute", "multiMall", "multi_mall", "copyGoods",
        "copy_goods", "spread", "toMall", "mallGoodsCreate", "createMallGoods"]

# 先找中文字符串「多店铺铺货」出现的模块
for js in sorted(JS.glob("*.js")):
    text = js.read_text(encoding="utf-8", errors="replace")
    if len(text) < 100000:
        continue
    print(f"\n{'=' * 70}\n{js.name}  ({len(text):,} chars)\n{'=' * 70}")
    for key in ("多店铺铺货", "铺货"):
        hits = [m.start() for m in re.finditer(re.escape(key), text)]
        if hits:
            print(f"\n  「{key}」出现 {len(hits)} 次")
            for pos in hits[:5]:
                s = max(0, pos - 400)
                print(f"    @{pos}: ...{text[s:pos + 400]}...\n")
