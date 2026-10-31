# -*- coding: utf-8 -*-
"""深挖 REA 发现：定位 getRisckInfo / crawlerInfo 的实现。"""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea\js")

PATTERNS = [
    r"getRisckInfo",
    r"crawlerInfo",
    r"getRisckInfoError",
    r"risckInfo",
]


def show(text: str, name: str, pat: str, ctx: int = 600, limit: int = 3) -> None:
    hits = list(re.finditer(pat, text))
    if not hits:
        return
    print(f"\n{'=' * 70}\n[{name}] {pat}  共 {len(hits)} 次\n{'=' * 70}")
    for m in hits[:limit]:
        s, e = max(0, m.start() - ctx), min(len(text), m.end() + ctx)
        print(f"  @{m.start()}: ...{text[s:e]}...\n")


def main() -> None:
    for js in sorted(JS.glob("*.js")):
        text = js.read_text(encoding="utf-8", errors="replace")
        if len(text) < 1000:
            continue
        for pat in PATTERNS:
            show(text, js.name, pat)


if __name__ == "__main__":
    main()
