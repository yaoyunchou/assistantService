# -*- coding: utf-8 -*-
"""直接调用 platform_goods_copy 接口，打印完整响应，定位失败原因。

只铺 1 个商品做诊断。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

# 小鲨鱼折扣店 在售商品里的第一个
SRC_MALL = 912574992
TGT_MALL = 849486977   # 彼选生活

COPY_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/platform_goods_copy', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const text = await r.text();
  return {status: r.status, body: text.slice(0, 3000)};
}
"""

LIST_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/mall_goods_list', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const d = await r.json();
  return {total: d.result && d.result.total, list: (d.result && d.result.list) || []};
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

        # 拿小鲨鱼在售商品
        src = page.evaluate(LIST_JS, {"mallIdList": [SRC_MALL], "status": "onSale",
                                      "page": 1, "pageSize": 50, "hasOuterId": None})
        print(f"小鲨鱼在售 {src['total']} 条")
        if not src["list"]:
            print("无商品")
            ctx.close()
            return

        goods = src["list"][0]
        gid = goods["platformGoodsId"]
        print(f"测试商品: {gid}  {goods.get('platformGoodsName','')[:40]}")

        # 铺货
        payload = {"sourceMallId": SRC_MALL, "sourcePlatformGoodsId": gid, "targetMallIdList": [TGT_MALL]}
        print(f"\n调用 copy: {json.dumps(payload)}")
        r = page.evaluate(COPY_JS, payload)
        print(f"  status={r['status']}")
        print(f"  body={r['body']}")

        # 等待并复查
        page.wait_for_timeout(4000)
        after = page.evaluate(LIST_JS, {"mallIdList": [TGT_MALL], "status": "onSale",
                                        "page": 1, "pageSize": 500, "hasOuterId": None})
        hit = [g for g in after["list"] if g.get("platformGoodsId") == gid]
        print(f"\n彼选生活在售 total={after['total']}，命中新商品={len(hit)}")

        ctx.close()


if __name__ == "__main__":
    main()
