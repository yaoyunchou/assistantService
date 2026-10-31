# -*- coding: utf-8 -*-
"""点开「多店铺铺货」弹窗，完整记录所有 XHR/fetch 请求（不拦截），找出接口。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"


def main() -> None:
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    reqs = []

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

        def on_req(req):
            if "mms.pinduoduo.com" in req.url and any(k in req.url for k in ("escort", "/api/", "janus")):
                reqs.append({"method": req.method, "url": req.url,
                             "post": (req.post_data or "")[:1500]})

        page.on("request", on_req)

        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(10000)
        print("page ready:", page.url)

        reqs.clear()
        print("\n[点击 多店铺铺货]")
        page.locator('text=多店铺铺货').first.click(timeout=8000)
        page.wait_for_timeout(4000)

        print(f"\n=== 点击后请求 {len(reqs)} 个 ===")
        for r in reqs:
            print(f"[{r['method']}] {r['url']}")
            if r["post"]:
                print(f"    POST: {r['post'][:500]}")

        # dump 弹窗 DOM
        popup_html = page.evaluate("""
        () => {
          const all = [...document.querySelectorAll('div')];
          // 找含「铺货店铺」的最小子树
          const target = all.filter(e => (e.innerText||'').includes('铺货店铺'))
                            .sort((a,b) => (a.innerText.length - b.innerText.length))[0];
          if (!target) return 'not found';
          // 往上找 2 层
          let root = target;
          for (let i = 0; i < 3 && root.parentElement; i++) root = root.parentElement;
          return root.outerHTML.slice(0, 8000);
        }
        """)
        (OUT / "popup_dom.html").write_text(popup_html, encoding="utf-8")
        print("\n弹窗DOM长度:", len(popup_html))
        print(popup_html[:1500])

        page.screenshot(path=str(OUT / "popup_final.png"))
        (OUT / "popup_reqs.json").write_text(json.dumps(reqs, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
