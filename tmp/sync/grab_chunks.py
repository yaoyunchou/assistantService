# -*- coding: utf-8 -*-
"""打开店铺商品页，记录所有加载的 JS chunk，并下载含有「铺货」的。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import requests

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync" / "js"
OUT.mkdir(parents=True, exist_ok=True)
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"


def main() -> None:
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    js_urls = set()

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
        page.on("response", lambda r: js_urls.add(r.url) if r.url.endswith(".js") else None)

        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(12000)
        # 触发弹窗以加载对应 chunk
        try:
            page.locator('text=多店铺铺货').first.click(timeout=8000)
            page.wait_for_timeout(4000)
        except Exception as e:  # noqa: BLE001
            print("click fail:", e)
        page.wait_for_timeout(3000)
        ctx.close()

    print(f"共 {len(js_urls)} 个 JS")
    hits = []
    for u in sorted(js_urls):
        name = u.split("?")[0].rsplit("/", 1)[-1]
        try:
            r = requests.get(u, timeout=40, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                continue
            text = r.text
            if "铺货" in text or "distribute" in text.lower():
                (OUT / name).write_text(text, encoding="utf-8")
                hits.append((name, len(text)))
                cnt = text.count("铺货")
                print(f"  ✅ {name}  {len(text):,} chars  铺货x{cnt}")
        except Exception:  # noqa: BLE001
            continue

    print(f"\n下载 {len(hits)} 个候选")


if __name__ == "__main__":
    main()
