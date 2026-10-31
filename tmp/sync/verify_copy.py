# -*- coding: utf-8 -*-
"""验证刚才的铺货是否成功：查彼选生活是否多了那个商品。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

TARGET_MALL = 849486977   # 彼选生活
GOODS_ID = 1020871070233  # 刚才铺的商品

FETCH_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/mall_goods_list', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const d = await r.json();
  return {total: d.result && d.result.total, list: (d.result && d.result.list) || [], err: d.errorMsg};
}
"""


def main() -> None:
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)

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

        for status in ("onSale", "offSale"):
            r = page.evaluate(FETCH_JS, {"mallIdList": [TARGET_MALL], "status": status,
                                         "page": 1, "pageSize": 500, "hasOuterId": None})
            hit = [g for g in r["list"] if g.get("platformGoodsId") == GOODS_ID]
            names = [g.get("platformGoodsName", "")[:40] for g in r["list"] if "眉笔" in (g.get("platformGoodsName") or "")]
            print(f"{status}: total={r['total']} got={len(r['list'])}")
            print(f"  精确命中({GOODS_ID}): {len(hit)}")
            print(f"  含'眉笔'的商品 {len(names)} 个: {names[:5]}")

        ctx.close()


if __name__ == "__main__":
    main()
