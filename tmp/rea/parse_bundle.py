# -*- coding: utf-8 -*-
"""解析 REA bundle 结果，提取 endpoints / routes / 脚本清单。"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\rea")


def main() -> None:
    d = json.loads((OUT / "bundle_raw.json").read_text(encoding="utf-8"))
    nr = d.get("normalized_result", {})
    inv = nr.get("route_inventory", {})
    cap = nr.get("capture", {})
    obs = nr.get("observations", {})
    comp = nr.get("completeness", {})

    print("=== SOURCES ===")
    for s in inv.get("sources", []):
        print(f"  {s.get('url','')[:100]}")
        print(f"     status={s.get('status')} sha={s.get('sha256','')[:16]}")

    print(f"\n=== CHUNKS: {len(obs.get('chunks', {}).get('nodes', []))} ===")
    for n in obs.get("chunks", {}).get("nodes", [])[:40]:
        print(f"  {n.get('bytes',0):>9,}  {n.get('url','')[:100]}")

    print(f"\n=== ENDPOINTS: {len(obs.get('endpoints', []))} ===")
    for e in obs.get("endpoints", [])[:80]:
        if isinstance(e, dict):
            print(f"  {e.get('value') or e.get('path') or e}")

    print(f"\n=== ROUTES: {len(obs.get('routes', []))} ===")
    for r in obs.get("routes", [])[:40]:
        print(f"  {r}")

    print(f"\n=== COMPLETENESS ===\n  {comp}")
    print(f"\n=== capture ===\n  {json.dumps(cap, ensure_ascii=False)[:400]}")


if __name__ == "__main__":
    main()
