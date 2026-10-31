# -*- coding: utf-8 -*-
"""点击左侧菜单项进入指定页面，抓取 URL / 表头 / 行结构 / 按钮。

用法：
    python tmp/probe/erp_open.py --menu 订单 --item 订单管理 --name audit_page
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "pdd_probe"

DUMP_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const tables = [];
  document.querySelectorAll('table').forEach((t) => {
    const heads = [...t.querySelectorAll('thead th')].map((th) => norm(th.innerText));
    const rows = [];
    t.querySelectorAll('tbody tr').forEach((tr) => {
      if (rows.length >= 5) return;
      const cells = [...tr.querySelectorAll('td')].map((td) => norm(td.innerText).slice(0, 60));
      if (cells.length) rows.push(cells);
    });
    tables.push({heads, rowCount: t.querySelectorAll('tbody tr').length, rows});
  });
  const buttons = [...document.querySelectorAll('button')].map((b) => norm(b.innerText)).filter(Boolean);
  return {tables, buttons: [...new Set(buttons)]};
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--menu", required=True)
    ap.add_argument("--item", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--wait", type=int, default=6000)
    args = ap.parse_args()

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

        reqs = []
        page.on("request", lambda r: reqs.append(r.url) if "erp" in r.url else None)

        page.goto("https://mms.pinduoduo.com/erp/home", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(6000)

        page.locator(".nav-menu-group", has_text=args.menu).first.click(timeout=8000)
        page.wait_for_timeout(1800)
        page.locator(f'a:text-is("{args.item}")').first.click(timeout=8000)
        page.wait_for_timeout(args.wait)

        print("URL:", page.url)
        print("TITLE:", page.title())
        print("\n--- BODY (3000) ---")
        print(page.inner_text("body")[:3000])

        data = page.evaluate(DUMP_JS)
        print("\n--- BUTTONS ---")
        print(data["buttons"])
        for i, t in enumerate(data["tables"]):
            print(f"\n--- TABLE {i} heads={t['heads']} rows={t['rowCount']} ---")
            for r in t["rows"]:
                print("   ", r)

        (OUT / f"{args.name}.html").write_text(page.content(), encoding="utf-8")
        page.screenshot(path=str(OUT / f"{args.name}.png"))
        print("\nshot:", OUT / f"{args.name}.png")
        print("\n--- erp requests ---")
        for u in reqs[-25:]:
            print("  ", u[:150])
        ctx.close()


if __name__ == "__main__":
    main()
