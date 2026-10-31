# -*- coding: utf-8 -*-
"""抓「多店铺铺货」弹窗背后的接口：打开弹窗、选目标店铺、只观察不提交。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

SRC_MALL = 912574992   # 小鲨鱼折扣店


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
            if "update_log" in u or "is_goods_new_user" in u:
                return
            try:
                body = resp.text()
            except Exception:  # noqa: BLE001
                return
            if not body.strip().startswith(("{", "[")):
                return
            captured.setdefault(f"{resp.request.method} {u.split('?')[0]}", {
                "method": resp.request.method, "url": u, "status": resp.status,
                "post": (resp.request.post_data or "")[:2000], "resp": body[:2000],
            })

        page.on("response", on_resp)

        # 用页面内 fetch 先把小鲨鱼在售商品列表拿到（用于后续铺货）
        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(8000)

        # 用 URL 参数或筛选器切到小鲨鱼
        print("[1] 筛选小鲨鱼折扣店")
        page.locator('input[placeholder="全部店铺"]').first.click()
        page.wait_for_timeout(1500)
        page.locator('li:has-text("小鲨鱼折扣店")').first.click()
        page.wait_for_timeout(800)
        page.locator('button:has-text("查询")').first.click()
        page.wait_for_timeout(5000)
        rows = page.locator("tbody tr").count()
        print(f"   行数={rows}")

        captured.clear()  # 只看弹窗相关

        print("\n[2] 打开第一行「多店铺铺货」弹窗")
        page.locator('text=多店铺铺货').first.click(timeout=8000)
        page.wait_for_timeout(3000)

        # 更宽松的弹窗检测
        dlg_info = page.evaluate("""
        () => {
          const norm = s => (s||'').replace(/\\s+/g,' ').trim();
          const cands = [...document.querySelectorAll('[class*="modal" i],[class*="dialog" i],[class*="drawer" i],[class*="popup" i]')]
            .filter(e => { const r = e.getBoundingClientRect(); return r.width > 200 && r.height > 100; });
          return cands.map(e => ({
            cls: (e.className||'').toString().slice(0,80),
            text: norm(e.innerText).slice(0, 500),
            rect: [Math.round(e.getBoundingClientRect().width), Math.round(e.getBoundingClientRect().height)],
          })).filter(x => x.text.length > 10);
        }
        """)
        print(f"   候选弹窗 {len(dlg_info)} 个")
        for d in dlg_info[:3]:
            print(f"   [{d['rect'][0]}x{d['rect'][1]}] {d['cls'][:50]}")
            print(f"      {d['text'][:400]}")

        page.screenshot(path=str(OUT / "popup2.png"))

        print("\n[3] 打开「铺货店铺」下拉，看选项")
        try:
            # 点击下拉框
            inp = page.locator('input[placeholder="请选择"]').first
            if inp.count() == 0:
                inp = page.locator('text=请选择').first
            inp.click(timeout=5000)
            page.wait_for_timeout(2500)
            opts = page.evaluate("""
            () => [...document.querySelectorAll('li,[class*="option" i]')]
              .map(e => (e.innerText||'').replace(/\\s+/g,' ').trim())
              .filter(t => t && t.length < 24 && t.includes('店'))
            """)
            print("   店铺选项:", list(dict.fromkeys(opts)))
        except Exception as e:  # noqa: BLE001
            print("   下拉失败:", e)

        page.screenshot(path=str(OUT / "popup3.png"))

        (OUT / "popup_api.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print(f"\n=== 弹窗期间捕获 {len(captured)} 个接口 ===")
    for k, d in captured.items():
        print(f"\n[{d['status']}] {k}")
        if d["post"]:
            print(f"   POST: {d['post'][:600]}")
        print(f"   RESP: {d['resp'][:300]}")


if __name__ == "__main__":
    main()
