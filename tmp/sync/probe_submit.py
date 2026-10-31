# -*- coding: utf-8 -*-
"""在弹窗里选店铺 + 点「直接铺货」，拦截真实提交，只观察接口与载荷。

安全策略：拦截所有 POST，只记录不发送。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

blocked = []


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

        def guard(route):
            req = route.request
            if req.method != "GET":
                blocked.append({"method": req.method, "url": req.url,
                                "post": (req.post_data or "")[:3000]})
                print(f"  [BLOCKED] {req.method} {req.url}")
                print(f"            {req.post_data or ''}"[:600])
                route.abort()
            else:
                route.continue_()

        page.route("**/*", guard)

        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(10000)
        print("ready:", page.url)

        # 1. 点开多店铺铺货
        page.locator('text=多店铺铺货').first.click(timeout=8000)
        page.wait_for_timeout(2500)

        # 2. 点开店铺下拉
        print("\n[2] 打开店铺下拉")
        sel = page.locator('[data-testid="beast-core-select-header"]').first
        print("   select count:", page.locator('[data-testid="beast-core-select-header"]').count())
        sel.click(timeout=6000)
        page.wait_for_timeout(2000)

        opts = page.evaluate("""
        () => [...document.querySelectorAll('[data-testid*="option" i], li, [class*="option" i]')]
          .map(e => ({txt: (e.innerText||'').replace(/\\s+/g,' ').trim(),
                      tid: e.getAttribute('data-testid') || '',
                      cls: (e.className||'').toString().slice(0,40)}))
          .filter(o => o.txt && o.txt.length < 24)
        """)
        print("   选项:")
        seen = set()
        for o in opts:
            if o["txt"] in seen:
                continue
            seen.add(o["txt"])
            print(f"      '{o['txt']}'  tid={o['tid']}  cls={o['cls'][:30]}")

        page.screenshot(path=str(OUT / "popup_options.png"))

        # 3. 选「彼选生活」
        print("\n[3] 选择彼选生活")
        try:
            page.locator('[data-testid*="option"]:has-text("彼选生活"), li:has-text("彼选生活")').first.click(timeout=6000)
            page.wait_for_timeout(1200)
            print("   selected")
        except Exception as e:  # noqa: BLE001
            print("   选择失败:", e)
            # 尝试用文本
            try:
                page.get_by_text("彼选生活", exact=True).first.click(timeout=5000)
                print("   selected via text")
            except Exception as e2:  # noqa: BLE001
                print("   仍失败:", e2)

        page.keyboard.press("Escape")
        page.wait_for_timeout(800)
        page.locator('[data-testid="beast-core-select-header"]').first.click(timeout=5000)
        page.wait_for_timeout(800)

        page.screenshot(path=str(OUT / "popup_after_select.png"))

        # 4. 点「直接铺货」——会被 guard 拦截
        print("\n[4] 点击「直接铺货」（提交将被拦截）")
        try:
            page.locator('button:has-text("直接铺货")').first.click(timeout=6000)
            page.wait_for_timeout(3000)
        except Exception as e:  # noqa: BLE001
            print("   点击失败:", e)

        print(f"\n=== 被拦截的写请求 {len(blocked)} 个 ===")
        (OUT / "distribute_reqs.json").write_text(json.dumps(blocked, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
