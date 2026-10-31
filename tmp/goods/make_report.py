# -*- coding: utf-8 -*-
"""生成各店铺商品清单报表（Excel + Markdown）。"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "goods"
DATA = json.loads((OUT / "mall_goods_full.json").read_text(encoding="utf-8"))

REPORT_DIR = ROOT / "docs" / "拼多多商品数据"
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    # 1) Excel：汇总 + 每店分 sheet
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "汇总"

    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4472C4")

    headers = ["店铺名称", "mallId", "在售", "下架", "合计"]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = head_font
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center")

    t_on = t_off = 0
    for name, v in DATA.items():
        on, off = len(v["onSale"]), len(v["offSale"])
        t_on += on
        t_off += off
        ws.append([name, v["mallId"], on, off, on + off])
    ws.append(["合计", "", t_on, t_off, t_on + t_off])
    for c in range(1, 6):
        ws.cell(row=ws.max_row, column=c).font = Font(bold=True)

    for i, w in enumerate([16, 14, 8, 8, 8], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # 每店一个 sheet
    for name, v in DATA.items():
        safe = name[:28]
        sh = wb.create_sheet(safe)
        sh.append(["状态", "商品ID", "商品名称", "商品编码", "图片"])
        for c in range(1, 6):
            cell = sh.cell(row=1, column=c)
            cell.font = head_font
            cell.fill = head_fill
        for status, key, label in (("onSale", "onSale", "在售"), ("offSale", "offSale", "下架")):
            for g in v[key]:
                sh.append([
                    label,
                    g.get("platformGoodsId"),
                    g.get("platformGoodsName"),
                    g.get("platformGoodsOuterId") or "",
                    g.get("platformGoodsImageUrl") or "",
                ])
        for i, w in enumerate([8, 18, 60, 20, 50], start=1):
            sh.column_dimensions[get_column_letter(i)].width = w
        sh.freeze_panes = "A2"

    xlsx = REPORT_DIR / "各店铺商品清单.xlsx"
    wb.save(xlsx)
    print("Excel:", xlsx)

    # 2) Markdown 摘要
    lines = ["# 各店铺商品清单（ERP 实测）", "",
             "> 数据来源：拼多多官方 ERP `/escort/origin_sku/mall_goods_list`",
             "> 采集时间：2026-10-29 15:5x", ""]
    lines.append("## 汇总")
    lines.append("")
    lines.append("| 店铺 | 在售 | 下架 | 合计 |")
    lines.append("|---|---:|---:|---:|")
    for name, v in DATA.items():
        on, off = len(v["onSale"]), len(v["offSale"])
        lines.append(f"| {name} | {on} | {off} | {on + off} |")
    lines.append(f"| **合计** | **{t_on}** | **{t_off}** | **{t_on + t_off}** |")
    lines.append("")

    for name, v in DATA.items():
        lines.append(f"## {name}（在售 {len(v['onSale'])}）")
        lines.append("")
        lines.append("| # | 商品ID | 商品名称 | 商品编码 |")
        lines.append("|---:|---|---|---|")
        for i, g in enumerate(v["onSale"], start=1):
            nm = (g.get("platformGoodsName") or "").replace("|", "\\|")
            oc = g.get("platformGoodsOuterId") or "-"
            lines.append(f"| {i} | {g.get('platformGoodsId')} | {nm} | {oc} |")
        lines.append("")

    md = REPORT_DIR / "各店铺商品清单.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    print("Markdown:", md)

    # 3) 控制台预览
    print("\n=== 在售商品（前几条/店）===")
    for name, v in DATA.items():
        print(f"\n{name}（在售 {len(v['onSale'])}）")
        for g in v["onSale"][:3]:
            print(f"   · {g.get('platformGoodsName', '')[:48]}")


if __name__ == "__main__":
    main()
