# -*- coding: utf-8 -*-
"""查清每个店铺有哪些商品：先拿店铺列表，再按店铺拉商品。

只读，不修改任何数据。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
sys.path.insert(0, str(ROOT / "src"))

OUT = ROOT / "tmp" / "goods"
OUT.mkdir(parents=True, exist_ok=True)

# 复用已成功克隆的 profile（含完整登录态），避免与运行中的如意助手抢锁
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"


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

        print("[1] 进入 ERP 商品页，加载 SDK...")
        page.goto("https://mms.pinduoduo.com/erp/goods/goods-info", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(9000)
        print("    URL:", page.url)

        # 2. 店铺列表
        print("\n[2] 获取店铺列表")
        malls = page.evaluate("""
        async () => {
          const r = await fetch('/escort/mall/list', { credentials: 'include' });
          return await r.json();
        }
        """)
        mall_list = ((malls.get("result") or {}).get("mallDTOList") or [])
        print(f"    店铺数: {len(mall_list)}")
        for m in mall_list:
            print(f"      mallId={m.get('mallId')}  {m.get('mallName')}  "
                  f"库存同步={m.get('isInventorySync')} 同步={m.get('isSync')}")
        (OUT / "malls.json").write_text(json.dumps(mall_list, ensure_ascii=False, indent=2), encoding="utf-8")

        # 3. 监听商品列表接口（点击页面触发，学习请求体）
        captured = []
        page.on("response", lambda r: captured.append(r) if "goods" in r.url.lower() and "list" in r.url.lower() else None)

        ctx.close()


if __name__ == "__main__":
    main()
