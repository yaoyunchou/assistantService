# -*- coding: utf-8 -*-
"""通过真实点击菜单学习各模块，记录真实 URL 并截图。"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "study"
OUT.mkdir(parents=True, exist_ok=True)

# (模块, 子菜单文字, 输出名)
TARGETS = [
    ("售后", "售后管理", "21_售后管理"),
    ("库存", "库存状况", "22_库存状况"),
    ("库存", "库存同步设置", "23_库存同步设置"),
    ("采购", "采购建议", "24_采购建议"),
    ("报表", "利润报表", "25_利润报表"),
    ("商品", "ERP商品资料", "26_ERP商品资料"),
    ("设置", "店铺设置", "27_店铺设置"),
]


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = OUT / "profile"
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

        WRITE = ("check_confirm", "/order/close", "/order/merge", "/order/split",
                 "/order/ship", "/order/deliver", "/refund", "/order/delete")

        def guard(route):
            if route.request.method != "GET" and any(k in route.request.url for k in WRITE):
                print(f"  [GUARD] {route.request.url}")
                route.abort()
            else:
                route.continue_()

        page.route("**/escort/**", guard)

        page.goto("https://mms.pinduoduo.com/erp/home", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(6500)

        for module, item, name in TARGETS:
            try:
                page.goto("https://mms.pinduoduo.com/erp/home", wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(4000)
                page.locator(".nav-menu-group", has_text=module).first.click(timeout=8000)
                page.wait_for_timeout(1500)
                page.locator(f'a:text-is("{item}")').first.click(timeout=8000)
                page.wait_for_timeout(6500)
                url = page.url
                body = page.inner_text("body")
                page.screenshot(path=str(OUT / f"{name}.png"))
                (OUT / f"{name}.txt").write_text(body, encoding="utf-8")
                print(f"[{name}] {module}/{item} -> {url} ({len(body)} chars)")
            except Exception as e:  # noqa: BLE001
                print(f"[{name}] 失败: {e}")

        ctx.close()


if __name__ == "__main__":
    main()
