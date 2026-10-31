# -*- coding: utf-8 -*-
"""探查 ERP 商品模块是否提供「跨店铺复制/同步商品」能力。

只读探查，不执行任何创建动作。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
OUT.mkdir(parents=True, exist_ok=True)
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

# 商品模块下的所有子页面
PAGES = [
    ("商品工具", "商品工具", "goods_tools"),
    ("商品", "店铺商品管理", "store_goods"),
    ("商品", "商品绑定关系", "binding"),
]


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

        for module, item, name in PAGES:
            try:
                page.goto("https://mms.pinduoduo.com/erp/home", wait_until="domcontentloaded", timeout=90_000)
                page.wait_for_timeout(5500)
                page.locator(".nav-menu-group", has_text=module).first.click(timeout=8000)
                page.wait_for_timeout(1500)
                page.locator(f'a:text-is("{item}")').first.click(timeout=8000)
                page.wait_for_timeout(8000)

                info = page.evaluate("""
                () => {
                  const norm = s => (s||'').replace(/\\s+/g,' ').trim();
                  const btns = [...document.querySelectorAll('button')].map(b => norm(b.innerText)).filter(Boolean);
                  const tabs = [...document.querySelectorAll('[class*="tab" i] > *')].map(e => norm(e.innerText)).filter(x => x && x.length < 24);
                  const heads = [...document.querySelectorAll('thead th')].map(t => norm(t.innerText)).filter(Boolean);
                  return {btns: [...new Set(btns)], tabs: [...new Set(tabs)].slice(0,20), heads,
                          url: location.href};
                }
                """)
                print(f"\n{'='*66}\n[{name}] {info['url']}")
                print("  按钮:", info["btns"])
                print("  页签:", info["tabs"])
                print("  表头:", info["heads"])
                page.screenshot(path=str(OUT / f"{name}.png"))
            except Exception as e:  # noqa: BLE001
                print(f"\n[{name}] 失败: {e}")

        ctx.close()


if __name__ == "__main__":
    main()
