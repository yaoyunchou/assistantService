# -*- coding: utf-8 -*-
"""探测待审核页的复选框结构与「审核」按钮的下拉菜单（全程拦截提交接口）。"""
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

        def on_route(route):
            if any(b in route.request.url for b in ("order/check", "order/confirm", "order/ship", "order/audit")):
                print(f"  [BLOCKED] {route.request.method} {route.request.url}")
                print(f"     body={(route.request.post_data or '')[:400]}")
                route.abort()
            else:
                route.continue_()

        page.route("**/escort/**", on_route)

        page.goto("https://mms.pinduoduo.com/erp/order/audit", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(8000)

        # 1) 复选框 DOM
        html = page.evaluate("""() => {
            const tr = document.querySelector('tbody tr');
            if (!tr) return 'no tr';
            const cb = tr.querySelector('input[type=checkbox]');
            const wrap = cb ? cb.closest('label') || cb.parentElement : null;
            return {
              trClass: tr.className,
              checkboxOuter: cb ? cb.outerHTML : null,
              wrapOuter: wrap ? wrap.outerHTML.slice(0, 600) : null,
              firstCellHtml: tr.children[0] ? tr.children[0].outerHTML.slice(0, 700) : null,
            };
        }""")
        print("=== CHECKBOX DOM ===")
        print(json.dumps(html, ensure_ascii=False, indent=1)[:2000])

        # 2) 尝试点击 label 勾选
        lab = page.locator('tbody tr').first.locator('label').first
        print("\nlabel count:", lab.count())
        if lab.count():
            lab.click(timeout=5000)
            page.wait_for_timeout(1500)
        txt = page.inner_text("body")
        import re
        m = re.search(r"本页已选(\d+)条", txt)
        print("selected after label click:", m.group(0) if m else "?")

        # 3) 点「审核」右侧下拉箭头（如果有）
        print("\n=== 审核按钮结构 ===")
        binfo = page.evaluate("""() => {
            const bs = [...document.querySelectorAll('button')];
            return bs.map((b) => ({text: (b.innerText||'').trim(), cls: b.className.slice(0,80),
                                   parentCls: (b.parentElement?.className||'').toString().slice(0,80)}));
        }""")
        for b in binfo[:20]:
            print("  ", b)

        # 4) 点审核，看是否有确认弹窗
        page.locator('button:has-text("审核")').first.click(timeout=8000)
        page.wait_for_timeout(2500)
        print("\nhas dialog:", page.locator('[role="dialog"], [class*="modal" i]').count())
        shot = OUT / "audit_after_click.png"
        page.screenshot(path=str(shot))
        print("shot:", shot)

        # 5) 抓一次 order/check 之类的接口（若被触发）
        print("\nURL:", page.url)
        ctx.close()


if __name__ == "__main__":
    main()
