# -*- coding: utf-8 -*-
"""分析：小鲨鱼折扣店的商品，在彼选生活/市客好品里是否已存在（避免重复铺货）。"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

OUT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService\tmp\goods")
DATA = json.loads((OUT / "mall_goods_full.json").read_text(encoding="utf-8"))

SRC = "小鲨鱼折扣店"
TARGETS = ["彼选生活", "市客好品"]


def names(mall: str, status: str = "onSale") -> dict:
    out = {}
    for g in DATA.get(mall, {}).get(status, []):
        nm = (g.get("platformGoodsName") or "").strip()
        if nm:
            out.setdefault(nm, []).append(g)
    return out


def main() -> None:
    src_on = names(SRC, "onSale")
    src_off = names(SRC, "offSale")
    print(f"源店铺 {SRC}：在售 {len(src_on)} 个商品名 / 下架 {len(src_off)} 个")
    print(f"  在售记录数 {len(DATA[SRC]['onSale'])}，下架记录数 {len(DATA[SRC]['offSale'])}\n")

    for tgt in TARGETS:
        t_on = names(tgt, "onSale")
        t_off = names(tgt, "offSale")
        already_on = [n for n in src_on if n in t_on]
        already_off = [n for n in src_on if n in t_off]
        need = [n for n in src_on if n not in t_on and n not in t_off]

        print(f"{'=' * 66}")
        print(f"目标店铺 {tgt}：在售 {len(t_on)} / 下架 {len(t_off)}")
        print(f"  源在售商品中：已在该店在售 {len(already_on)} 个")
        print(f"                已在该店下架 {len(already_off)} 个")
        print(f"                需要新铺货 {len(need)} 个")

        if already_on:
            print(f"\n  ✅ 已存在（无需重复铺货）：")
            for n in already_on:
                print(f"      · {n[:52]}")
        if need:
            print(f"\n  🆕 需要铺货的：")
            for n in need:
                print(f"      · {n[:52]}")
        print()

    # 汇总表
    print("=" * 66)
    print("【结论汇总】")
    for tgt in TARGETS:
        t_on = names(tgt, "onSale")
        t_off = names(tgt, "offSale")
        already = [n for n in src_on if n in t_on or n in t_off]
        need = [n for n in src_on if n not in t_on and n not in t_off]
        print(f"{tgt}: 已有 {len(already)} / 待铺 {len(need)} / 源共 {len(src_on)}")


if __name__ == "__main__":
    main()
