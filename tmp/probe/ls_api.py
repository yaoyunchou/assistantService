# -*- coding: utf-8 -*-
"""列出已捕获的 ERP 接口清单。"""
import json
from pathlib import Path

d = json.loads(Path("tmp/pdd_probe/erp_api.json").read_text(encoding="utf-8"))
print(f"total {len(d)}")
for k, v in d.items():
    print(f"{v['method']:5s} {v['status']} {k}")
