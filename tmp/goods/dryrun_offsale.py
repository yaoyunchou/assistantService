# -*- coding: utf-8 -*-
"""真机演练：用真实浏览器验证下架脚本能正确定位这 2 个商品。

dryRun（confirm=False），只定位 + 读状态，绝不点「下架」。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
sys.path.insert(0, str(ROOT / "src"))

CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"
TARGETS = [
    {"goods_id": "1014468726352", "shop": "大鱼精选数码", "name": "洽洽山核桃瓜子200g"},
    {"goods_id": "1014631941812", "shop": "大鱼精选数码", "name": "小零君爆米花焦糖味180g"},
]


def main() -> None:
    from playwright.sync_api import sync_playwright

    from spider.pinduoduo.flows.manage_goods import run_offsale, summarize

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

        print("=== dryRun 演练（不会点下架）===")
        result = run_offsale(page, TARGETS, confirm=False)
        print(" summary:", summarize(result))
        print(" success:", result.get("success"))
        print(" page_url:", result.get("page_url"))
        print(" offline:", json.dumps(result.get("offline"), ensure_ascii=False))
        print(" skipped:", json.dumps(result.get("skipped"), ensure_ascii=False))
        print(" failed :", json.dumps(result.get("failed"), ensure_ascii=False))
        if result.get("error"):
            print(" error  :", result["error"])
        print(" log:")
        for line in result.get("log") or []:
            print("   ", line)

        page.screenshot(path=str(ROOT / "tmp" / "goods" / "offsale_dryrun.png"), full_page=False)
        (ROOT / "tmp" / "goods" / "offsale_dryrun.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
