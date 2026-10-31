# -*- coding: utf-8 -*-
"""遍历 ERP 左侧导航，抓取所有模块及其子菜单（hover 展开）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "pdd_probe"
OUT.mkdir(parents=True, exist_ok=True)

EXTRACT_SUBMENU_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  document.querySelectorAll('a[href]').forEach((a) => {
    const t = norm(a.innerText);
    if (!t || t.length > 24) return;
    const r = a.getBoundingClientRect();
    if (r.width < 10 || r.height < 8) return;
    out.push({
      text: t,
      href: a.getAttribute('href') || '',
      x: Math.round(r.x), y: Math.round(r.y),
    });
  });
  return out;
}
"""


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright
    import shutil

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    clone = OUT / "pool_clone"
    if clone.exists():
        shutil.rmtree(clone, ignore_errors=True)
    shutil.copytree(POOL_PROFILE, clone, ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*"))

    menus = ["订单", "售后", "采购", "库存", "报表", "商品", "设置", "教程"]
    result = {}

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(clone), headless=False, no_viewport=True, executable_path=exe,
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            locale="zh-CN", timezone_id="Asia/Shanghai",
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  "--disable-web-security", "--disable-site-isolation-trials", "--start-maximized"],
        )
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://mms.pinduoduo.com/erp/home", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(7000)
        print("entered:", page.url)

        for name in menus:
            try:
                loc = page.locator(f'li:has(span:text-is("{name}"))').first
                if loc.count() == 0:
                    print(f"[{name}] 未找到")
                    continue
                loc.hover(timeout=5000)
                page.wait_for_timeout(1800)
                sub = page.evaluate(EXTRACT_SUBMENU_JS)
                # 只保留弹出的子菜单：x 在左侧 0~260，且不是顶级导航
                subs = [s for s in sub if s["x"] < 280 and s["href"] and s["text"] != name]
                # 去重
                seen, uniq = set(), []
                for s in subs:
                    k = (s["text"], s["href"])
                    if k not in seen:
                        seen.add(k)
                        uniq.append(s)
                result[name] = uniq
                print(f"\n=== {name} ({len(uniq)}) ===")
                for s in uniq:
                    print(f"   {s['text']:16s} {s['href']}")
                page.screenshot(path=str(OUT / f"menu_{name}.png"))
            except Exception as e:  # noqa: BLE001
                print(f"[{name}] 失败: {e}")

        (OUT / "erp_menus.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()
        print("\nsaved:", OUT / "erp_menus.json")


if __name__ == "__main__":
    main()
