# -*- coding: utf-8 -*-
"""在弹窗作用域内操作店铺下拉：diff 出选项节点并点击。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"


def snapshot(page):
    return page.evaluate("""
    () => [...document.querySelectorAll('div,li')].map((e, i) => ({
      i, text: (e.innerText||'').replace(/\\s+/g,' ').trim().slice(0,30),
      cls: (e.className||'').toString().slice(0,60),
      rect: (() => { const r = e.getBoundingClientRect(); return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]; })(),
    })).filter(x => x.rect[2] > 30 && x.rect[3] > 8 && x.text)
    """)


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
        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(10000)

        # 打开弹窗
        page.locator('text=多店铺铺货').first.click(timeout=8000)
        page.wait_for_timeout(2500)
        print("popover:", page.locator(".PP_popoverContent_5-184-0").count())

        before = {x["text"] for x in snapshot(page)}

        # 只点弹窗内的输入框
        pop = page.locator(".PP_popoverContent_5-184-0")
        inp = pop.locator('[data-testid="beast-core-select-htmlInput"]')
        print("popup input count:", inp.count())
        inp.first.click(timeout=6000)
        page.wait_for_timeout(2500)

        after = snapshot(page)
        new_nodes = [x for x in after if x["text"] not in before]
        print(f"\n新增节点 {len(new_nodes)} 个：")
        for n in new_nodes[:30]:
            print(f"  [{n['rect']}] '{n['text'][:24]}'  cls={n['cls'][:45]}")

        page.screenshot(path=str(OUT / "dd2.png"))
        (OUT / "dd2.json").write_text(json.dumps(new_nodes, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
