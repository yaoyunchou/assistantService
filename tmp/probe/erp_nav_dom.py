# -*- coding: utf-8 -*-
"""检查 ERP 左侧导航 DOM 结构，弄清子菜单如何展开。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
OUT = ROOT / "tmp" / "pdd_probe"

DUMP_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const li = document.querySelector('li');
  // 找到包含左侧菜单的容器
  const side = document.querySelector('ul') || document.body;
  const walk = (el, depth) => {
    if (depth > 4) return null;
    const r = el.getBoundingClientRect();
    const node = {
      tag: el.tagName,
      cls: (el.className || '').toString().slice(0, 100),
      text: norm(el.children.length === 0 ? el.textContent : '').slice(0, 40),
      rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
      children: [],
    };
    for (const c of el.children) {
      const n = walk(c, depth + 1);
      if (n) node.children.push(n);
    }
    return node;
  };
  return walk(side, 0);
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

        # 1. 打印第一个 li 的 outerHTML
        html = page.evaluate("""() => {
            const li = [...document.querySelectorAll('li')].find(x => (x.innerText||'').trim().startsWith('订单'));
            return li ? li.outerHTML : 'not found';
        }""")
        print("=== LI outerHTML ===")
        print(html[:2500])

        # 2. 点击「订单」再抓子菜单
        li = page.locator('li', has_text="订单").first
        print("\nli count:", li.count())
        li.click(timeout=5000)
        page.wait_for_timeout(2500)
        print("after click URL:", page.url)
        after = page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('a[href]').forEach((a) => {
                const t = (a.innerText||'').replace(/\\s+/g,' ').trim();
                const r = a.getBoundingClientRect();
                if (!t || t.length > 26 || r.width < 10) return;
                out.push({text: t, href: a.getAttribute('href'), x: Math.round(r.x), y: Math.round(r.y)});
            });
            return out;
        }""")
        print("\n=== after click links ===")
        for a in after[:60]:
            print(f"  x={a['x']:4d} y={a['y']:4d} {a['text'][:24]:26s} {a['href']}")

        page.screenshot(path=str(OUT / "after_click_order.png"))
        ctx.close()


if __name__ == "__main__":
    main()
