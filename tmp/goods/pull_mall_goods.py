# -*- coding: utf-8 -*-
"""按店铺拉取全部商品（在售 + 全部状态），汇总每个店铺有多少商品。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "goods"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

FETCH_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/mall_goods_list', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    credentials: 'include',
  });
  const text = await r.text();
  let d = null;
  try { d = JSON.parse(text); } catch (e) {}
  return {
    status: r.status,
    errorCode: d && d.errorCode,
    errorMsg: d && d.errorMsg,
    total: d && d.result && (d.result.total ?? d.result.totalCount),
    count: ((d && d.result && d.result.list) || []).length,
    list: (d && d.result && d.result.list) || [],
    keys: d && d.result ? Object.keys(d.result) : [],
  };
}
"""


def main() -> None:
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    malls = json.loads((OUT / "malls.json").read_text(encoding="utf-8"))

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(CLONE), headless=False, no_viewport=True, executable_path=exe,
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            locale="zh-CN", timezone_id="Asia/Shanghai",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  "--disable-web-security", "--disable-site-isolation-trials", "--start-maximized"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(9000)
        print("ready:", page.url)

        # 先看接口返回结构（第一次调用）
        probe = page.evaluate(FETCH_JS, {"mallIdList": [], "status": "onSale", "page": 1, "pageSize": 5, "hasOuterId": None})
        print(f"\n[probe] keys={probe['keys']} total={probe['total']} count={probe['count']} err={probe['errorCode']}")
        if probe["list"]:
            print("样本字段:", list(probe["list"][0].keys())[:40])
            print("样本:", json.dumps(probe["list"][0], ensure_ascii=False)[:800])

        # 每个店铺 × 每种状态
        summary = {}
        for mall in malls:
            mid, mname = mall["mallId"], mall["mallName"]
            summary[mname] = {"mallId": mid}
            for status in ("onSale", "offSale", ""):
                payload = {"mallIdList": [mid], "status": status, "page": 1, "pageSize": 500, "hasOuterId": None}
                r = page.evaluate(FETCH_JS, payload)
                label = status or "all"
                summary[mname][label] = r["total"] if r["total"] is not None else r["count"]
                if status == "onSale":
                    summary[mname]["onSaleList"] = r["list"]
                    summary[mname]["onSaleCount"] = r["count"]
                print(f"  {mname:10s} status={label:8s} total={summary[mname][label]} got={r['count']}")

        (OUT / "mall_goods.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print("\n=== 汇总 ===")
    for name, v in summary.items():
        print(f"{name:12s} 在售={v.get('onSale')}  下架={v.get('offSale')}  全部={v.get('all')}")


if __name__ == "__main__":
    main()
