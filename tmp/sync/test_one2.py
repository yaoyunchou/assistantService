# -*- coding: utf-8 -*-
"""单商品试铺：真实铺 1 个商品到「彼选生活」，同时记录提交接口。

成功后即可用它批量铺剩余商品。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

TARGET = "彼选生活"
reqs = []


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

        IGNORE = ("pmm", "t.gif", "xg.pfb", "update_log", "user_front_config", "uid_front_config",
                  "public/dialog", "mall_goods_list", "exception_summary", "warehouse/list",
                  "print_template", "sku_category", "sku_brand", "sku_label", "mall/list",
                  "getAuthToken", "show_mms_erp", "is_goods_new_user", "order_flag",
                  "ship_address", "cloud_printer", "supplier", "address_package")

        def on_req(req):
            u = req.url
            if "mms.pinduoduo.com" not in u:
                return
            if any(k in u for k in IGNORE):
                return
            reqs.append({"method": req.method, "url": u, "post": (req.post_data or "")[:3000]})

        page.on("request", on_req)

        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(10000)
        print("ready:", page.url, "| 共有:", page.locator("tbody tr").count(), "行")

        # 1. 打开第一行的多店铺铺货
        print("\n[1] 打开第一个商品的「多店铺铺货」")
        first_row = page.locator("tbody tr").first
        prod_name = first_row.inner_text()[:60].replace("\n", " ")
        print("   商品:", prod_name)
        page.locator("tbody tr").first.locator('text=多店铺铺货').click(timeout=8000)
        page.wait_for_timeout(2500)

        # 2. 选目标店铺
        print(f"\n[2] 选择 {TARGET}")
        pop = page.locator(".PP_popoverContent_5-184-0")
        pop.locator('[data-testid="beast-core-select-htmlInput"]').first.click(timeout=6000)
        page.wait_for_timeout(2000)
        opt = page.locator(f'.cIL_item_5-184-0:has-text("{TARGET}")').first
        print("   选项 count:", page.locator(f'.cIL_item_5-184-0:has-text("{TARGET}")').count())
        opt.click(timeout=6000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / "t1_selected.png"))

        # 收起下拉浮层（它挂在 body 上，会挡住按钮）
        page.keyboard.press("Escape")
        page.wait_for_timeout(800)
        try:
            page.locator(".PP_popoverContent_5-184-0").first.click(position={"x": 5, "y": 5}, timeout=3000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(800)

        # 3. 提交
        reqs.clear()
        print("\n[3] 点击「直接铺货」")
        pop.locator('button:has-text("直接铺货")').first.click(timeout=8000)
        page.wait_for_timeout(6000)

        print(f"\n=== 提交请求 {len(reqs)} ===")
        for r in reqs:
            print(f"[{r['method']}] {r['url']}")
            if r["post"]:
                print(f"    {r['post'][:900]}")

        toast = page.evaluate("""() => {
          const t = [...document.querySelectorAll('[class*="toast" i],[class*="message" i],[class*="notification" i],[class*="alert" i]')]
            .map(e => (e.innerText||'').trim()).filter(x => x && x.length < 60);
          return [...new Set(t)].slice(0,6);
        }""")
        print("\n页面提示:", toast)
        page.screenshot(path=str(OUT / "t1_result.png"))

        (OUT / "submit_reqs.json").write_text(json.dumps(reqs, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
