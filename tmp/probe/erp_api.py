# -*- coding: utf-8 -*-
"""抓取 ERP 页面的后台接口（URL + 请求体 + 响应结构），用于评估 API 直连可行性。"""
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

TARGETS = [
    ("audit", "/erp/order/audit"),
    ("all", "/erp/order/all"),
]


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = OUT / "pool_clone"
    if clone.exists():
        shutil.rmtree(clone, ignore_errors=True)
    shutil.copytree(POOL_PROFILE, clone, ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*"))

    captured = {}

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

        def on_resp(resp):
            url = resp.url
            if "pddpic" in url or "static" in url or ".js" in url or ".css" in url or ".png" in url:
                return
            if "mms.pinduoduo.com" not in url:
                return
            if not any(k in url for k in ("/api/", "erp", "order", "query", "list")):
                return
            try:
                body = resp.text()
            except Exception:  # noqa: BLE001
                return
            if len(body) > 12000:
                return
            captured.setdefault(url.split("?")[0], {
                "url": url,
                "status": resp.status,
                "method": resp.request.method,
                "postData": (resp.request.post_data or "")[:1200],
                "body": body[:2000],
            })

        page.on("response", on_resp)

        for name, path in TARGETS:
            page.goto("https://mms.pinduoduo.com" + path, wait_until="domcontentloaded", timeout=90_000)
            page.wait_for_timeout(8000)
            print(f"[{name}] {page.url}")

        (OUT / "erp_api.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print(f"\n=== captured {len(captured)} endpoints ===")
    for u, d in captured.items():
        print(f"\n[{d['status']}] {d['method']} {u}")
        if d["postData"]:
            print(f"   POST: {d['postData'][:300]}")
        print(f"   RESP: {d['body'][:280]}")


if __name__ == "__main__":
    main()
