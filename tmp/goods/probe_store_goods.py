# -*- coding: utf-8 -*-
"""进入「店铺商品管理」页，抓店铺商品列表接口及请求参数。"""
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
            if not any(k in u.lower() for k in ("goods", "sku", "mall_goods", "platform")):
                return
            try:
                body = resp.text()
            except Exception:  # noqa: BLE001
                return
            if not body.strip().startswith("{"):
                return
            captured.setdefault(u.split("?")[0], {
                "url": u, "status": resp.status, "method": resp.request.method,
                "post": (resp.request.post_data or "")[:2500],
                "resp": body[:3000],
                "respLen": len(body),
            })

        page.on("response", on_resp)

        # 从首页点菜单进入「店铺商品管理」
        page.goto("https://mms.pinduoduo.com/erp/home", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(6000)
        page.locator(".nav-menu-group", has_text="商品").first.click(timeout=8000)
        page.wait_for_timeout(1500)
        page.locator('a:text-is("店铺商品管理")').first.click(timeout=8000)
        page.wait_for_timeout(10000)
        print("URL:", page.url)

        # 打印页面里的下拉/筛选，找店铺筛选控件
        info = page.evaluate("""
        () => {
          const norm = s => (s||'').replace(/\\s+/g,' ').trim();
          const inputs = [...document.querySelectorAll('input')].map(i => ({
            ph: i.placeholder, name: i.name, cls: (i.className||'').slice(0,50)
          }));
          const selects = [...document.querySelectorAll('[class*="select" i]')].map(e => norm(e.innerText).slice(0,40)).filter(Boolean);
          const btns = [...document.querySelectorAll('button')].map(b => norm(b.innerText)).filter(Boolean);
          const heads = [...document.querySelectorAll('thead th')].map(t => norm(t.innerText)).filter(Boolean);
          return {inputs: inputs.slice(0,25), selects: [...new Set(selects)].slice(0,30),
                  btns: [...new Set(btns)].slice(0,30), heads};
        }
        """)
        print("\n--- 表头 ---", info["heads"])
        print("--- 按钮 ---", info["btns"])
        print("--- 下拉 ---", info["selects"])
        print("--- 输入框 ---", [i["ph"] for i in info["inputs"] if i["ph"]][:20])

        page.screenshot(path=str(OUT / "store_goods.png"), full_page=False)
        (OUT / "store_goods_api.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print(f"\n=== 捕获 {len(captured)} ===")
    for u, d in captured.items():
        print(f"[{d['status']}] {d['method']} {u}  len={d['respLen']}")
        if d["post"]:
            print(f"    POST: {d['post'][:400]}")


if __name__ == "__main__":
    main()
