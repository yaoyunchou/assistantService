# -*- coding: utf-8 -*-
"""查看关键接口的请求体与响应结构。"""
import json
from pathlib import Path

d = json.loads(Path("tmp/pdd_probe/erp_api.json").read_text(encoding="utf-8"))
for k in ("https://mms.pinduoduo.com/escort/order/list", "https://mms.pinduoduo.com/escort/order/summary"):
    v = d.get(k)
    if not v:
        print("missing", k)
        continue
    print("=" * 70)
    print(k, v["method"], v["status"])
    print("--- POST DATA ---")
    print(v["postData"][:1200])
    print("--- RESPONSE (2000) ---")
    print(v["body"][:2000])
    print()
