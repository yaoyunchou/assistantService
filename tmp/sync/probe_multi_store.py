# -*- coding: utf-8 -*-
"""探查「多店铺铺货」功能：筛选小鲨鱼折扣店，点开一个商品的多店铺铺货，看弹窗结构。

不提交任何操作。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"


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

        # 严格只读：拦截任何写操作
        WRITE = ("/create", "/save", "/add", "/copy", "/publish", "/sync", "/update", "/delete", "/bind")

        def guard(route):
            if route.request.method != "GET" and any(k in route.request.url.lower() for k in WRITE):
                print(f"  [GUARD-BLOCKED] {route.request.method} {route.request.url}")
                route.abort()
            else:
                route.continue_()

        page.route("**/escort/**", guard)

        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(8000)

        # 筛选小鲨鱼折扣店
        print("[1] 选择店铺：小鲨鱼折扣店")
        try:
            sel = page.locator('input[placeholder="全部店铺"]').first
            sel.click()
            page.wait_for_timeout(1200)
            opt = page.locator('li:has-text("小鲨鱼折扣店"), [class*="option"]:has-text("小鲨鱼折扣店")').first
            opt.click(timeout=6000)
            page.wait_for_timeout(1000)
            page.locator('button:has-text("查询")').first.click()
            page.wait_for_timeout(5000)
        except Exception as e:  # noqa: BLE001
            print("   筛选失败:", e)

        rows = page.locator("tbody tr").count()
        print(f"   行数: {rows}")
        body = page.inner_text("body")
        import re
        m = re.search(r"共有\s*(\d+)\s*条", body)
        print(f"   计数: {m.group(0) if m else '?'}")

        # 找第一行的「多店铺铺货」
        print("\n[2] 点击第一行「多店铺铺货」")
        link = page.locator('a:has-text("多店铺铺货"), span:has-text("多店铺铺货"), button:has-text("多店铺铺货")').first
        print("   link count:", page.locator('text=多店铺铺货').count())
        if page.locator('text=多店铺铺货').count():
            page.locator('text=多店铺铺货').first.click(timeout=8000)
            page.wait_for_timeout(3500)
            print("   URL:", page.url)
            print("   dialog count:", page.locator('[role="dialog"], [class*="modal" i], [class*="Modal"]').count())

            dlg = page.locator('[role="dialog"], [class*="modal" i]').first
            if dlg.count():
                print("\n--- 弹窗内容 ---")
                print(dlg.inner_text()[:2000])
            page.screenshot(path=str(OUT / "multi_store_popup.png"))
            print("\nshot:", OUT / "multi_store_popup.png")

        ctx.close()


if __name__ == "__main__":
    main()
