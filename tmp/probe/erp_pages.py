# -*- coding: utf-8 -*-
"""批量探测 ERP 核心页面：表头 / 按钮 / 页签 / 行样例 / 接口。"""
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

PAGES = [
    ("all", "/erp/order/all"),
    ("delivering", "/erp/order/delivering"),
    ("delivered", "/erp/order/delivered"),
    ("presell", "/erp/order/presell"),
    ("aftersale", "/erp/after-sale/manage"),
    ("stock", "/erp/stock/status"),
    ("goods", "/erp/goods/list"),
]

DUMP_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const tabs = [...document.querySelectorAll('[class*="tab" i] > *, [role="tab"], [class*="Tab"] > *')]
     .map((e) => norm(e.innerText)).filter((x) => x && x.length < 24);
  const buttons = [...document.querySelectorAll('button')].map((b) => norm(b.innerText)).filter(Boolean);
  // 表头：抓表头单元格
  const heads = [...document.querySelectorAll('thead th, [class*="header" i] [class*="cell" i], [class*="th" i]')]
     .map((e) => norm(e.innerText)).filter((x) => x && x.length < 20).slice(0, 40);
  const counts = norm(document.body.innerText).match(/共有\s*(\d+)\s*条/g) || [];
  return {tabs: [...new Set(tabs)].slice(0, 40), buttons: [...new Set(buttons)], heads: [...new Set(heads)], counts};
}
"""


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = OUT / "pool_clone"
    if clone.exists():
        shutil.rmtree(clone, ignore_errors=True)
    shutil.copytree(POOL_PROFILE, clone, ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*"))

    summary = {}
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

        apis = []
        page.on("request", lambda r: apis.append(r.url) if ("erp" in r.url or "/api/" in r.url) and "pddpic" not in r.url else None)

        for name, path in PAGES:
            apis.clear()
            try:
                page.goto("https://mms.pinduoduo.com" + path, wait_until="domcontentloaded", timeout=90_000)
                page.wait_for_timeout(6500)
                data = page.evaluate(DUMP_JS)
                body = page.inner_text("body")
                data["url"] = page.url
                data["counts"] = data.get("counts", [])
                data["bodyHead"] = body[:700]
                data["apis"] = [u for u in apis if "/api/" in u or "query" in u.lower()][-12:]
                summary[name] = data
                print(f"\n{'=' * 70}\n[{name}] {path} -> {page.url}")
                print("  counts:", data["counts"])
                print("  tabs:", data["tabs"][:22])
                print("  buttons:", data["buttons"][:26])
                page.screenshot(path=str(OUT / f"page_{name}.png"))
            except Exception as e:  # noqa: BLE001
                print(f"[{name}] 失败: {e}")

        (OUT / "erp_pages.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()
        print("\nsaved:", OUT / "erp_pages.json")


if __name__ == "__main__":
    main()
