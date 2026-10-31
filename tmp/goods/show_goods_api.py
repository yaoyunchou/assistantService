# -*- coding: utf-8 -*-
"""查看 sku/goods_list 与店铺商品列表接口的完整结构。"""
import json
from pathlib import Path

OUT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\goods")
d = json.loads((OUT / "goods_api.json").read_text(encoding="utf-8"))

print("=== 所有捕获接口 ===")
for u, v in d.items():
    print(f"{v['method']:5s} {v['status']} {u}")

for key in ("https://mms.pinduoduo.com/escort/sku/goods_list",):
    v = d.get(key)
    if not v:
        continue
    print(f"\n{'='*70}\n{key}")
    print("POST:", v["post"])
    print("RESP head:", v["resp"][:2500])
