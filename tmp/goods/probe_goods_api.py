# -*- coding: utf-8 -*-
"""探测商品列表接口：打开商品页，抓取所有 goods/search 相关请求与响应。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "goods"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"


def main() -> None:
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    captured = {}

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

        def on_resp(resp):
            u = resp.url
            if "mms.pinduoduo.com" not in u or "pddpic" in u:
                return
            if not any(k in u.lower() for k in ("goods", "sku", "product")):
                return
            try:
                body = resp.text()
            except Exception:  # noqa: BLE001
                return
            if len(body) > 30000:
                body = body[:30000] + "...<truncated>"
            captured.setdefault(u.split("?")[0], {
                "url": u, "status": resp.status, "method": resp.request.method,
                "post": (resp.request.post_data or "")[:2000], "resp": body[:3000],
            })

        page.on("response", on_resp)

        for path in ("/erp/goods/goods-info", "/erp/goods/store-goods"):
            try:
                page.goto("https://mms.pinduoduo.com" + path, wait_until="domcontentloaded", timeout=90_000)
                page.wait_for_timeout(9000)
                print(f"[{path}] -> {page.url}")
            except Exception as e:  # noqa: BLE001
                print(f"[{path}] fail: {e}")

        (OUT / "goods_api.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print(f"\n=== 捕获 {len(captured)} 个接口 ===")
    for u, d in captured.items():
        print(f"\n[{d['status']}] {d['method']} {u}")
        if d["post"]:
            print(f"   POST: {d['post'][:300]}")
        print(f"   RESP: {d['resp'][:250]}")


if __name__ == "__main__":
    main()
