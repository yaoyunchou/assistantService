# -*- coding: utf-8 -*-
"""ERP 学习巡览：逐页打开并截图，用于人工阅读理解业务流程。

只读浏览，不点击任何提交类按钮。
用法：
    python tmp/probe/study.py --batch order
    python tmp/probe/study.py --batch other
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "study"
OUT.mkdir(parents=True, exist_ok=True)

BATCHES = {
    "order": [
        ("01_订单全流程", "/erp/order/flow"),
        ("02_全部订单", "/erp/order/all"),
        ("03_待审核", "/erp/order/audit"),
        ("04_待发货", "/erp/order/delivering"),
        ("05_已发货", "/erp/order/delivered"),
        ("06_预售订单", "/erp/order/presell"),
        ("07_异常订单", "/erp/order/all?status=EXCEPTION"),
    ],
    "other": [
        ("11_售后管理", "/erp/after-sale/manage"),
        ("12_库存状况", "/erp/stock"),
        ("13_采购建议", "/erp/purchase"),
        ("14_利润报表", "/erp/report"),
        ("15_商品资料", "/erp/goods"),
        ("16_设置", "/erp/setting"),
    ],
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", default="order")
    args = ap.parse_args()

    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = OUT / "profile"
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

        # 只读保护：仅拦截明确会改变数据的操作，放行所有查询类接口
        WRITE_PATTERNS = (
            "check_confirm", "/order/close", "/order/merge", "/order/split",
            "/order/ship", "/order/deliver", "/refund", "/order/delete",
            "submit_exception", "order/update",
        )

        def guard(route):
            url = route.request.url
            if route.request.method != "GET" and any(k in url for k in WRITE_PATTERNS):
                print(f"  [GUARD-BLOCKED] {route.request.method} {url}")
                route.abort()
            else:
                route.continue_()

        page.route("**/escort/**", guard)

        for name, path in BATCHES[args.batch]:
            try:
                page.goto("https://mms.pinduoduo.com" + path, wait_until="domcontentloaded", timeout=90_000)
                page.wait_for_timeout(6500)
                final = page.url
                shot = OUT / f"{name}.png"
                page.screenshot(path=str(shot))
                body = page.inner_text("body")
                (OUT / f"{name}.txt").write_text(body, encoding="utf-8")
                print(f"[{name}] {path} -> {final}  ({len(body)} chars)")
            except Exception as e:  # noqa: BLE001
                print(f"[{name}] 失败: {e}")

        ctx.close()
        print("\nsaved to", OUT)


if __name__ == "__main__":
    main()
