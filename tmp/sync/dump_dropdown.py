# -*- coding: utf-8 -*-
"""展开多店铺铺货弹窗的店铺下拉，dump 选项真实 DOM。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
OUT = ROOT / "tmp" / "sync"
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
        page.goto("https://mms.pinduoduo.com/erp/goods/platform-goods", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(10000)

        page.locator('text=多店铺铺货').first.click(timeout=8000)
        page.wait_for_timeout(2500)

        # 点 select header 展开
        page.locator('[data-testid="beast-core-select-header"]').first.click(timeout=6000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / "dropdown_open.png"))

        dump = page.evaluate("""
        () => {
          const out = [];
          // 所有可见、含店铺名的容器
          document.querySelectorAll('div,li,span').forEach(e => {
            const t = (e.innerText||'').trim();
            if (!t || t.length > 20) return;
            if (!/店$|店铺|好品|生活|代购|数码|小卖铺|文创|折扣/.test(t)) return;
            const r = e.getBoundingClientRect();
            if (r.width < 20 || r.height < 10) return;
            out.push({
              tag: e.tagName, text: t,
              tid: e.getAttribute('data-testid') || '',
              cls: (e.className||'').toString().slice(0,70),
              role: e.getAttribute('role') || '',
              rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
            });
          });
          return out;
        }
        """)
        print(f"候选节点 {len(dump)} 个：")
        for d in dump[:30]:
            print(f"  <{d['tag']}> '{d['text']}' tid={d['tid']} role={d['role']} rect={d['rect']}")
            print(f"      cls={d['cls'][:60]}")

        # 也 dump 整个 dropdown 容器
        dd = page.evaluate("""
        () => {
          const els = [...document.querySelectorAll('[class*="dropdown" i],[class*="popup" i],[class*="menu" i],[class*="listbox" i],[role="listbox"],[role="option"]')];
          return els.map(e => ({
            cls: (e.className||'').toString().slice(0,70),
            role: e.getAttribute('role')||'',
            text: (e.innerText||'').replace(/\\s+/g,' ').trim().slice(0,200),
            visible: e.getBoundingClientRect().height > 0,
          })).filter(x => x.visible);
        }
        """)
        print(f"\n下拉容器 {len(dd)} 个：")
        for d in dd[:15]:
            print(f"  cls={d['cls'][:50]} role={d['role']}")
            print(f"     text={d['text'][:150]}")

        (OUT / "dropdown_dump.json").write_text(json.dumps({"nodes": dump, "containers": dd},
                                                          ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
