# -*- coding: utf-8 -*-
"""验证 mallIdList 筛选：不传 mallIdList 时是全量，传入应只返回该店。"""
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
  const d = await r.json();
  const list = (d.result && d.result.list) || [];
  const byMall = {};
  list.forEach(g => { byMall[g.mallName] = (byMall[g.mallName] || 0) + 1; });
  return {
    errorCode: d.errorCode, errorMsg: d.errorMsg,
    total: d.result && d.result.total,
    count: list.length,
    hasNext: d.result && d.result.hasNext,
    byMall,
  };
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

        tests = [
            ("全量 onSale", {"mallIdList": [], "status": "onSale", "page": 1, "pageSize": 500, "hasOuterId": None}),
            ("大鱼文创 onSale", {"mallIdList": [841035155], "status": "onSale", "page": 1, "pageSize": 500, "hasOuterId": None}),
            ("乐品小卖铺 onSale", {"mallIdList": [901344969], "status": "onSale", "page": 1, "pageSize": 500, "hasOuterId": None}),
            ("全量 offSale", {"mallIdList": [], "status": "offSale", "page": 1, "pageSize": 500, "hasOuterId": None}),
        ]
        for label, payload in tests:
            r = page.evaluate(FETCH_JS, payload)
            print(f"\n[{label}] total={r['total']} got={r['count']} hasNext={r['hasNext']} err={r['errorMsg']}")
            print(f"   按店铺分布: {r['byMall']}")

        ctx.close()


if __name__ == "__main__":
    main()
