# -*- coding: utf-8 -*-
"""分析 9 家店铺之间的商品重叠情况。"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\goods")
DATA = json.loads((OUT / "mall_goods_full.json").read_text(encoding="utf-8"))


def main() -> None:
    # 同名商品出现在哪些店
    name_to_malls = defaultdict(list)
    for mall, v in DATA.items():
        for g in v["onSale"]:
            nm = (g.get("platformGoodsName") or "").strip()
            if nm:
                name_to_malls[nm].append(mall)

    multi = {n: m for n, m in name_to_malls.items() if len(m) > 1}
    print(f"在售商品去重：{len(name_to_malls)} 个不同商品名，总记录 270 条")
    print(f"跨店重复的商品名：{len(multi)} 个\n")

    print("=== 出现在 2 家以上店铺的商品 TOP 20 ===")
    for nm, malls in sorted(multi.items(), key=lambda x: -len(x[1]))[:20]:
        print(f"[{len(malls)}店] {nm[:42]}")
        print(f"        {'、'.join(malls)}")

    # 每店独有商品数
    print("\n=== 各店商品独有/共享 ===")
    for mall, v in DATA.items():
        names = {(g.get("platformGoodsName") or "").strip() for g in v["onSale"]} - {""}
        unique = [n for n in names if len(name_to_malls[n]) == 1]
        print(f"{mall:<12} 在售 {len(v['onSale']):>3} | 去重后 {len(names):>3} | 独有 {len(unique):>3}")

    # 商品编码覆盖
    print("\n=== 商品编码（outerId）覆盖 ===")
    tot = with_code = 0
    for mall, v in DATA.items():
        for g in v["onSale"]:
            tot += 1
            if (g.get("platformGoodsOuterId") or "").strip():
                with_code += 1
    print(f"在售 {tot} 条，有商品编码 {with_code} 条（{with_code / tot * 100:.1f}%）")


if __name__ == "__main__":
    main()
