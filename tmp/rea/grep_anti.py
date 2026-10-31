# -*- coding: utf-8 -*-
"""下载 ERP 主 bundle 并搜索 anti-content 签名相关代码。"""
from __future__ import annotations

import re
from pathlib import Path

import requests

OUT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea\js")
OUT.mkdir(parents=True, exist_ok=True)

URLS = {
    "msfeChunk.js": "https://mms-static.pddpic.com/erp/static/js/msfeChunk.5448d76e.chunk.v20261026201242_4512329b.js",
    "modulesChunk.js": "https://mms-static.pddpic.com/erp/static/js/modulesChunk.8c7cb6d1.chunk.v20261026201242_4512329b.js",
    "main.js": "https://mms-static.pddpic.com/erp/static/js/main.b92930af.chunk.v20261026201242_4512329b.js",
    "core.js": "https://mms-static.pddpic.com/main/js/core-3.0.1.js",
    "runtime.js": "https://mms-static.pddpic.com/erp/static/js/runtime~main.abf50eae.chunk.v20261026201242_4512329b.js",
}

PATTERNS = [
    "anti-content", "antiContent", "anti_content",
    "AntiContent", "riskControl", "risk_control",
]


def main() -> None:
    for name, url in URLS.items():
        p = OUT / name
        if p.exists() and p.stat().st_size > 1000:
            print(f"[skip] {name} ({p.stat().st_size:,})")
            continue
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
            p.write_bytes(r.content)
            print(f"[ok] {name}: {len(r.content):,} bytes")
        except Exception as e:  # noqa: BLE001
            print(f"[fail] {name}: {e}")

    print("\n=== 搜索 anti-content ===")
    for name in URLS:
        p = OUT / name
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for pat in PATTERNS:
            for m in re.finditer(re.escape(pat), text, re.I):
                s = max(0, m.start() - 300)
                e = min(len(text), m.end() + 300)
                snippet = text[s:e].replace("\n", " ")
                print(f"\n[{name}] {pat} @ {m.start()}")
                print(f"  ...{snippet}...")
                break  # 每个 pattern 只看第一次


if __name__ == "__main__":
    main()
