# -*- coding: utf-8 -*-
"""完整拉取 9 家店铺的商品明细（在售 + 下架），带节流避免风控。"""
from __future__ import annotations

import json
import sys
import time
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
  const d = await r.json();
  return {
    errorCode: d.errorCode, errorMsg: d.errorMsg,
    total: d.result && d.result.total,
    list: (d.result && d.result.list) || [],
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

        result = {}
        for mall in malls:
            mid, mname = mall["mallId"], mall["mallName"]
            entry = {"mallId": mid, "onSale": [], "offSale": []}
            for status, key in (("onSale", "onSale"), ("offSale", "offSale")):
                payload = {"mallIdList": [mid], "status": status, "page": 1, "pageSize": 500, "hasOuterId": None}
                r = page.evaluate(FETCH_JS, payload)
                if r["errorMsg"]:
                    print(f"  ! {mname} {status}: {r['errorMsg']}，重试...")
                    time.sleep(4)
                    r = page.evaluate(FETCH_JS, payload)
                entry[key] = r["list"]
                print(f"  {mname:12s} {status:8s} total={r['total']} got={len(r['list'])}")
                time.sleep(1.5)   # 节流防风控
            result[mname] = entry

        (OUT / "mall_goods_full.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print("\n=== 各店商品汇总 ===")
    print(f"{'店铺':<14}{'在售':>6}{'下架':>6}{'合计':>6}")
    t_on = t_off = 0
    for name, v in result.items():
        on, off = len(v["onSale"]), len(v["offSale"])
        t_on += on
        t_off += off
        print(f"{name:<14}{on:>6}{off:>6}{on + off:>6}")
    print(f"{'合计':<14}{t_on:>6}{t_off:>6}{t_on + t_off:>6}")
    print("\nsaved:", OUT / "mall_goods_full.json")


if __name__ == "__main__":
    main()
