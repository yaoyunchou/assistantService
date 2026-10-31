# -*- coding: utf-8 -*-
"""打开待审核页第一笔订单的「查看详情」，学习详情弹窗的完整字段。"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "study"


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
        page.goto("https://mms.pinduoduo.com/erp/order/audit", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(9000)

        print("rows:", page.locator("tbody tr").count())
        page.locator('a:text-is("查看详情"), span:text-is("查看详情")').first.click(timeout=8000)
        page.wait_for_timeout(4500)
        print("after click URL:", page.url)

        # 新标签页？
        if len(ctx.pages) > 1:
            detail = ctx.pages[-1]
            detail.wait_for_timeout(5000)
            print("detail url:", detail.url)
            detail.screenshot(path=str(OUT / "31_订单详情.png"))
            (OUT / "31_订单详情.txt").write_text(detail.inner_text("body"), encoding="utf-8")
            print("saved detail from new tab")
        else:
            page.screenshot(path=str(OUT / "31_订单详情.png"))
            (OUT / "31_订单详情.txt").write_text(page.inner_text("body"), encoding="utf-8")
            print("saved from same page")

        ctx.close()


if __name__ == "__main__":
    main()
