# -*- coding: utf-8 -*-
"""诊断两个目标店铺的可铺货状态（只调用 copy 试 1 个，看返回）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

SRC_MALL = 912574992
TARGETS = {"彼选生活": 849486977, "市客好品": 883793400}

COPY_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/platform_goods_copy', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  return await r.text();
}
"""

LIST_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/mall_goods_list', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const d = await r.json();
  return {list: (d.result && d.result.list) || []};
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

        src = page.evaluate(LIST_JS, {"mallIdList": [SRC_MALL], "status": "onSale",
                                      "page": 1, "pageSize": 50, "hasOuterId": None})
        gid = src["list"][0]["platformGoodsId"]
        print(f"测试商品 {gid}\n")

        for name, mid in TARGETS.items():
            payload = {"sourceMallId": SRC_MALL, "sourcePlatformGoodsId": gid, "targetMallIdList": [mid]}
            raw = page.evaluate(COPY_JS, payload)
            print(f"=== {name} (mallId={mid}) ===")
            try:
                d = json.loads(raw)
                res = d.get("result") or {}
                print(f"  success={res.get('success')} total={res.get('total')}")
                for f in (res.get("failedItem") or []):
                    print(f"  ❌ {f.get('errorCode')}: {f.get('errorMessage')}")
            except Exception:  # noqa: BLE001
                print("  raw:", raw[:400])
            print()

        ctx.close()


if __name__ == "__main__":
    main()
