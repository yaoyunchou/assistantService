# -*- coding: utf-8 -*-
"""探测：1) escort 接口的鉴权 header  2) 审核按钮点击后的弹窗结构（不提交）。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "pdd_probe"


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = OUT / "pool_clone"
    if clone.exists():
        shutil.rmtree(clone, ignore_errors=True)
    shutil.copytree(POOL_PROFILE, clone, ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*"))

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(clone), headless=False, no_viewport=True, executable_path=exe,
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            locale="zh-CN", timezone_id="Asia/Shanghai",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  "--disable-web-security", "--disable-site-isolation-trials", "--start-maximized"],
        )
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        headers_seen = {}

        def on_req(req):
            if "escort/order/list" in req.url:
                headers_seen.update(dict(req.headers))

        page.on("request", on_req)

        # 安全阀：拦截所有可能真正提交审核/发货的接口，只观察不落地
        BLOCKED = ("order/check", "order/confirm", "order/ship", "order/audit", "order/deliver")

        def on_route(route):
            if any(b in route.request.url for b in BLOCKED):
                print(f"  [BLOCKED] {route.request.method} {route.request.url}")
                print(f"     body={ (route.request.post_data or '')[:300] }")
                route.abort()
            else:
                route.continue_()

        page.route("**/escort/**", on_route)

        page.goto("https://mms.pinduoduo.com/erp/order/audit", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(8000)

        print("=== escort/order/list headers ===")
        for k, v in headers_seen.items():
            if k.lower() in ("cookie", "user-agent", "referer"):
                print(f"  {k}: <len {len(v)}>")
            else:
                print(f"  {k}: {v}")

        # 勾选第一行订单
        print("\n=== 勾选订单 ===")
        first = page.locator('tbody tr').first
        print("rows:", page.locator("tbody tr").count())
        cb = first.locator('input[type="checkbox"]').first
        if cb.count():
            cb.evaluate("el => el.click()")
            page.wait_for_timeout(1500)
            print("checked ok")
        txt = page.inner_text("body")
        import re
        m = re.search(r"本页已选(\d+)条", txt)
        print("selected:", m.group(0) if m else "未识别")

        # 点审核按钮，看是否弹窗（不提交）
        print("\n=== 点击审核 ===")
        btn = page.locator('button:has-text("审核")').first
        print("btn count:", page.locator('button:has-text("审核")').count())
        btn.click(timeout=8000)
        page.wait_for_timeout(3000)
        print("URL after:", page.url)
        print("has dialog:", page.locator('[role="dialog"], .PDD-modal, [class*="modal"]').count())

        body_after = page.inner_text("body")
        # 抓弹窗文本
        dlg = page.locator('[role="dialog"], [class*="modal"]').first
        if dlg.count():
            try:
                print("--- DIALOG TEXT ---")
                print(dlg.inner_text()[:1500])
            except Exception as e:  # noqa: BLE001
                print("dialog text fail:", e)
        else:
            print("--- 无弹窗，审核可能直接提交 ---")
            print("body diff (last 800):", body_after[-800:])

        page.screenshot(path=str(OUT / "audit_dialog.png"))
        print("\nshot:", OUT / "audit_dialog.png")
        ctx.close()


if __name__ == "__main__":
    main()
