# -*- coding: utf-8 -*-
"""精确核验（带重试与限流处理）。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

SRC_MALL = 912574992
TGT = {"市客好品": 883793400, "彼选生活": 849486977}

LIST_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/mall_goods_list', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const d = await r.json();
  if (d.errorCode !== 20000) return {err: d.errorMsg, list: [], total: None};
  return {list: (d.result && d.result.list) || [], total: d.result && d.result.total};
}
"""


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
        page.wait_for_timeout(9000)

        def get(mid, st, retries=4):
            for k in range(retries):
                r = page.evaluate(LIST_JS, {"mallIdList": [mid], "status": st,
                                            "page": 1, "pageSize": 500, "hasOuterId": None})
                if r.get("err"):
                    print(f"    (限流重试 {k+1}: {r['err']})")
                    time.sleep(6)
                    continue
                return r
            return {"list": [], "total": None, "err": "failed"}

        src = get(SRC_MALL, "onSale")
        src_names = {(g.get("platformGoodsName") or "").strip() for g in src["list"]} - {""}
        print(f"源 小鲨鱼折扣店 在售: {len(src['list'])} 条 / {len(src_names)} 个商品名\n")
        time.sleep(3)

        for name, mid in TGT.items():
            on = get(mid, "onSale")
            time.sleep(3)
            off = get(mid, "offSale")
            time.sleep(3)
            on_names = {(g.get("platformGoodsName") or "").strip() for g in on["list"]} - {""}
            off_names = {(g.get("platformGoodsName") or "").strip() for g in off["list"]} - {""}
            covered = src_names & (on_names | off_names)
            missing = src_names - on_names - off_names
            print(f"{'='*62}")
            print(f"{name}: 在售 {len(on['list'])} / 下架 {len(off['list'])}  (total={on['total']}/{off['total']})")
            print(f"  覆盖 {len(covered)}/{len(src_names)}")
            if missing:
                for m in sorted(missing):
                    print(f"    · {m[:54]}")
            else:
                print("  ✅ 全覆盖")
            print()

        ctx.close()


if __name__ == "__main__":
    main()
