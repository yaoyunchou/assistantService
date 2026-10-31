# -*- coding: utf-8 -*-
"""遍历 ERP 左侧导航（.nav-menu-group），点击每个模块抓取完整子菜单。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "pdd_probe"

# 抓点击后左侧面板出现过的所有可点击文字（含非 a 标签）
PANEL_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  document.querySelectorAll('li, a, span, div').forEach((el) => {
    const t = norm(el.innerText);
    if (!t || t.length > 26) return;
    const r = el.getBoundingClientRect();
    if (r.width < 20 || r.height < 10 || r.height > 46) return;
    if (r.x < 0 || r.x > 320) return;   // 左侧面板区域
    if (r.y < 45) return;                // 跳过顶部
    out.push({
      text: t, tag: el.tagName,
      cls: (el.className || '').toString().slice(0, 60),
      href: el.getAttribute && el.getAttribute('href') ? el.getAttribute('href') : '',
      x: Math.round(r.x), y: Math.round(r.y), h: Math.round(r.height),
    });
  });
  return out;
}
"""


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=POOL_PROFILE, profile="Default")
    from playwright.sync_api import sync_playwright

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
                item = page.locator(".nav-menu-group", has_text=name).first
                if item.count() == 0:
                    print(f"[{name}] 未找到 nav-menu-group")
                    continue
                item.click(timeout=8000)
                page.wait_for_timeout(2200)
                items = page.evaluate(PANEL_JS)
                seen, uniq = set(), []
                for it in items:
                    k = (it["text"], it["y"])
                    if k in seen:
                        continue
                    seen.add(k)
                    uniq.append(it)
                # 过滤掉只有模块名本身的项
                result[name] = uniq
                print(f"\n=== {name} ({len(uniq)}) url={page.url} ===")
                for s in uniq:
                    print(f"   y={s['y']:4d} x={s['x']:4d} {s['tag']:5s} {s['text'][:28]:30s} {s['href'][:44]}")
                page.screenshot(path=str(OUT / f"nav_{name}.png"))
            except Exception as e:  # noqa: BLE001
                print(f"[{name}] 失败: {e}")

        (OUT / "erp_menus.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()
        print("\nsaved:", OUT / "erp_menus.json")


if __name__ == "__main__":
    main()
