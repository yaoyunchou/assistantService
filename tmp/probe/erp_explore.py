# -*- coding: utf-8 -*-
"""用浏览器池 profile 打开拼多多 ERP 页面并抓取菜单/页面结构。

用法：
    python tmp/probe/erp_explore.py --path /erp/
    python tmp/probe/erp_explore.py --path /erp/order/audit --name audit
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "pdd_probe"
OUT.mkdir(parents=True, exist_ok=True)

NAV_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  document.querySelectorAll('a, li, div, span').forEach((el) => {
    const t = norm(el.innerText);
    if (!t || t.length > 30) return;
    const r = el.getBoundingClientRect();
    if (r.width < 10 || r.height < 10 || r.height > 60) return;
    // 只保留左侧导航区域
    if (r.x > 220 && r.y > 120) return;
    const a = el.tagName === 'A' ? el : el.querySelector('a[href]');
    out.push({
      text: t, tag: el.tagName,
      href: a ? (a.getAttribute('href') || '') : '',
      cls: (el.className || '').toString().slice(0, 80),
      x: Math.round(r.x), y: Math.round(r.y),
    });
  });
  // 去重，按 y 排序
  const seen = new Set();
  return out.filter((o) => {
    const k = o.text + '|' + o.y;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  }).sort((a, b) => a.y - b.y || a.x - b.x);
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default="/erp/")
    ap.add_argument("--name", default="erp")
    ap.add_argument("--wait", type=int, default=8000)
    args = ap.parse_args()

    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    print(f"cookies={len(cookies)}")

    from playwright.sync_api import sync_playwright

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    # 复用浏览器池 profile 的副本，避免与运行中的助手抢锁
    import shutil
    clone = OUT / "pool_clone"
    if clone.exists():
        shutil.rmtree(clone, ignore_errors=True)
    shutil.copytree(POOL_PROFILE, clone, ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*"))

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(clone),
            headless=False,
            no_viewport=True,
            executable_path=exe,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-web-security",
                "--disable-site-isolation-trials",
                "--start-maximized",
            ],
        )
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://mms.pinduoduo.com" + args.path, wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(args.wait)

        print("URL:", page.url)
        print("TITLE:", page.title())
        body = page.inner_text("body")
        print("--- BODY ---")
        print(body[:4000])

        items = page.evaluate(NAV_JS)
        (OUT / f"{args.name}_nav.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"--- NAV ({len(items)}) ---")
        for it in items[:120]:
            print(f"  y={it['y']:4d} x={it['x']:4d} {it['tag']:5s} {it['text'][:26]:28s} {it['href'][:40]}")

        (OUT / f"{args.name}.html").write_text(page.content(), encoding="utf-8")
        page.screenshot(path=str(OUT / f"{args.name}.png"))
        print("shot:", OUT / f"{args.name}.png")
        ctx.close()


if __name__ == "__main__":
    main()
