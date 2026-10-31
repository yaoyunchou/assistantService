# -*- coding: utf-8 -*-
"""批量铺货：小鲨鱼折扣店 → 市客好品（跳过已存在 + 补差价商品）。

通过页面内 fetch 调用 platform_goods_copy，带节流与失败重试。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
CLONE = ROOT / "tmp" / "pdd_probe" / "pool_clone"

SRC_MALL = 912574992          # 小鲨鱼折扣店
TGT = {"市客好品": 883793400}  # 彼选生活被二级惩罚，跳过

EXCLUDE_KEYWORDS = ["补收差价"]

LIST_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/mall_goods_list', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const d = await r.json();
  if (d.errorCode !== 20000) return {err: d.errorMsg, list: [], total: 0};
  return {list: (d.result && d.result.list) || [], total: d.result && d.result.total};
}
"""

COPY_JS = r"""
async (payload) => {
  const r = await fetch('/escort/origin_sku/platform_goods_copy', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload), credentials: 'include',
  });
  const t = await r.text();
  try { return {http: r.status, data: JSON.parse(t)}; }
  catch (e) { return {http: r.status, raw: t.slice(0, 500)}; }
}
"""


def norm(s: str) -> str:
    return (s or "").strip()


def main() -> None:
    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    report = {}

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

        # 源店铺在售商品
        src = page.evaluate(LIST_JS, {"mallIdList": [SRC_MALL], "status": "onSale",
                                      "page": 1, "pageSize": 500, "hasOuterId": None})
        src_list = src["list"]
        print(f"源店铺在售: {len(src_list)} 条")

        for tgt_name, tgt_id in TGT.items():
            print(f"\n{'='*64}\n目标: {tgt_name} ({tgt_id})")

            # 目标店铺现有商品（在售 + 下架）
            exist = set()
            for st in ("onSale", "offSale"):
                r = page.evaluate(LIST_JS, {"mallIdList": [tgt_id], "status": st,
                                             "page": 1, "pageSize": 500, "hasOuterId": None})
                for g in r["list"]:
                    exist.add(norm(g.get("platformGoodsName")))
                print(f"  目标现有 {st}: {len(r['list'])} 条")
                time.sleep(1)

            # 计算待铺清单
            todo, skipped_dup, skipped_kw = [], [], []
            seen_gids = set()
            for g in src_list:
                gid = g.get("platformGoodsId")
                name = norm(g.get("platformGoodsName"))
                if gid in seen_gids:
                    continue
                seen_gids.add(gid)
                if any(k in name for k in EXCLUDE_KEYWORDS):
                    skipped_kw.append(name)
                    continue
                if name in exist:
                    skipped_dup.append(name)
                    continue
                todo.append(g)

            print(f"  → 待铺 {len(todo)} | 跳过重复 {len(skipped_dup)} | 跳过关键字 {len(skipped_kw)}")

            ok, fail = [], []
            for i, g in enumerate(todo, 1):
                gid = g["platformGoodsId"]
                name = norm(g.get("platformGoodsName"))
                payload = {"sourceMallId": SRC_MALL, "sourcePlatformGoodsId": gid,
                           "targetMallIdList": [tgt_id]}
                r = page.evaluate(COPY_JS, payload)
                res = (r.get("data") or {}).get("result") or {}
                if res.get("success"):
                    ok.append({"goodsId": gid, "name": name})
                    print(f"  [{i}/{len(todo)}] ✅ {name[:36]}")
                else:
                    fails = res.get("failedItem") or []
                    msg = fails[0].get("errorMessage") if fails else str(r)[:160]
                    # 频率限制：退避重试一次
                    if "频繁" in str(msg):
                        print(f"  [{i}/{len(todo)}] ⏳ 限流，等待 20s 后重试 {name[:30]}")
                        time.sleep(20)
                        r = page.evaluate(COPY_JS, payload)
                        res = (r.get("data") or {}).get("result") or {}
                        if res.get("success"):
                            ok.append({"goodsId": gid, "name": name})
                            print(f"  [{i}/{len(todo)}] ✅ (重试成功) {name[:36]}")
                            time.sleep(3)
                            continue
                        fails = res.get("failedItem") or []
                        msg = fails[0].get("errorMessage") if fails else str(r)[:160]

                    fail.append({"goodsId": gid, "name": name, "error": msg})
                    print(f"  [{i}/{len(todo)}] ❌ {name[:36]} -> {msg}")
                    if "惩罚" in str(msg):
                        print("     ⚠️ 店铺处于惩罚状态，中止该店铺")
                        break
                time.sleep(3.5)   # 加大节流

            report[tgt_name] = {"ok": ok, "fail": fail,
                                "skipped_dup": len(skipped_dup), "skipped_kw": len(skipped_kw)}
            print(f"\n  结果: 成功 {len(ok)} / 失败 {len(fail)}")

        (OUT / "copy_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()

    print("\n报告已保存:", OUT / "copy_report.json")


if __name__ == "__main__":
    main()
