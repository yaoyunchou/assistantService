# -*- coding: utf-8 -*-
"""单商品试铺：完整记录「直接铺货」的提交接口，并让这一次真实生效。

先铺 1 个商品到「彼选生活」，验证接口行为。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

TARGET_MALL_NAME = "彼选生活"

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

        def on_req(req):
            u = req.url
            if "mms.pinduoduo.com" not in u:
                return
            if any(k in u for k in ("pmm", "t.gif", "xg.pfb", "update_log", "user_front_config",
                                    "uid_front_config", "public/dialog", "mall_goods_list",
                                    "exception_summary", "mall/list", "warehouse/list")):
                return
            reqs.append({"method": req.method, "url": u, "post": (req.post_data or "")[:3000]})

        page.on("request", on_req)

        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(10000)
        print("ready:", page.url)

        print("\n[1] 筛选小鲨鱼折扣店")
        page.locator('input[placeholder="全部店铺"]').first.click()
        page.wait_for_timeout(1500)
        page.locator('[data-testid*="option"]:has-text("小鲨鱼折扣店")').first.click(timeout=8000)
        page.wait_for_timeout(800)
        page.keyboard.press("Escape")
        page.locator('button:has-text("查询")').first.click()
        page.wait_for_timeout(5000)
        print("   行数:", page.locator("tbody tr").count())

        print("\n[2] 打开第一个商品的「多店铺铺货」")
        page.locator('text=多店铺铺货').first.click(timeout=8000)
        page.wait_for_timeout(2500)

        print(f"\n[3] 选择店铺: {TARGET_MALL_NAME}")
        page.locator('[data-testid="beast-core-select-header"]').first.click(timeout=6000)
        page.wait_for_timeout(2000)
        page.screenshot(path=str(OUT / "select_options.png"))
        try:
            page.locator(f'[data-testid*="option"]:has-text("{TARGET_MALL_NAME}")').first.click(timeout=6000)
            print("   OK 已选中")
        except Exception as e:  # noqa: BLE001
            print("   点击失败:", e)
        page.wait_for_timeout(1000)

        page.keyboard.press("Escape")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "before_submit.png"))

        reqs.clear()
        print("\n[4] 点击「直接铺货」（真实提交 1 个商品）")
        try:
            page.locator('button:has-text("直接铺货")').first.click(timeout=8000)
            page.wait_for_timeout(5000)
        except Exception as e:  # noqa: BLE001
            print("   点击失败:", e)

        print(f"\n=== 提交期间请求 {len(reqs)} ===")
        for r in reqs:
            print(f"[{r['method']}] {r['url']}")
            if r["post"]:
                print(f"    {r['post'][:800]}")

        toast = page.evaluate("""() => {
          const t = [...document.querySelectorAll('[class*="toast" i],[class*="message" i],[class*="notification" i]')]
            .map(e => (e.innerText||'').trim()).filter(Boolean);
          return [...new Set(t)].slice(0,5);
        }""")
        print("\n提示信息:", toast)

        page.screenshot(path=str(OUT / "after_submit.png"))
        (OUT / "submit_reqs.json").write_text(json.dumps(reqs, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
