# -*- coding: utf-8 -*-
"""从 Google Chrome profile 读取拼多多 cookie 并用 Playwright 打开 ERP 探测。

用法：
    python tmp/probe/chrome_probe.py --scan
    python tmp/probe/chrome_probe.py --path /erp/
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

CHROME_USER_DATA = Path(r"C:\Users\yao\AppData\Local\Google\Chrome\User Data")
OUT = ROOT / "tmp" / "pdd_probe"
OUT.mkdir(parents=True, exist_ok=True)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SKIP = {
    "GrShaderCache", "ShaderCache", "GraphiteDawnCache", "SmartCardReader",
    "BrowserMetrics", "Crashpad", "CertificateRevocation", "component_crx_cache",
    "extensions_crx_cache", "hyphen-data", "MEIPreload", "OptimizationHints",
    "OriginTrials", "PKIMetadata", "Segmentation Platform", "Subresource Filter",
    "WidevineCdm", "First Run", "ZxcvbnData", "SafetyTips", "SSLErrorAssistant",
}

MENU_JS = r"""
() => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  const sel = 'a[href], [role="menuitem"], li, [class*="menu"] , [class*="Menu"] , [class*="nav"] a, [class*="Nav"] a';
  document.querySelectorAll(sel).forEach((el) => {
    const t = norm(el.innerText);
    if (!t || t.length > 40) return;
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) return;
    const a = el.tagName === 'A' ? el : el.querySelector('a[href]');
    out.push({
      text: t,
      href: a ? (a.getAttribute('href') || '') : '',
      cls: (el.className || '').toString().slice(0, 70),
      x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
    });
  });
  return out;
}
"""


def scan() -> None:
    key = ck._get_master_key(CHROME_USER_DATA)
    print("chrome master key: ok")
    for prof in sorted(CHROME_USER_DATA.iterdir()):
        if not prof.is_dir() or prof.name in SKIP:
            continue
        cookies_file = prof / "Network" / "Cookies"
        if not cookies_file.is_file():
            continue
        try:
            rows = ck._read_profile_cookies(CHROME_USER_DATA, prof.name, key, host_filter="pinduoduo.com")
        except Exception as e:  # noqa: BLE001
            print(f"[{prof.name}] 读取失败: {e}")
            continue
        names = sorted({r["name"] for r in rows})
        key_names = [n for n in names if n in ("mms_b84d1838", "JSESSIONID", "PASS_ID", "SUB_PASS_ID")]
        import datetime as dt
        mt = dt.datetime.fromtimestamp(cookies_file.stat().st_mtime)
        print(f"\n[{prof.name}] cookies={len(rows)} keys={key_names} mtime={mt:%m-%d %H:%M}")
        for r in rows:
            if r["name"] in ("mms_b84d1838", "JSESSIONID", "PASS_ID", "SUB_PASS_ID", "user_uin"):
                print(f"    {r['domain']:26s} {r['name']:16s} len={len(r['value'])} exp={r['expires']}")


def probe(path: str, profile: str, headless: bool) -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=CHROME_USER_DATA, profile=profile)
    print(f"cookies={len(cookies)}")
    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(OUT / f"profile_{profile.replace(' ', '_')}"),
            headless=headless,
            no_viewport=True,
            executable_path=exe,
            user_agent=UA,
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-web-security",
                "--disable-site-isolation-trials",
                "--start-maximized",
            ],
        )
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://mms.pinduoduo.com" + path, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(7000)
        print("URL:", page.url)
        print("TITLE:", page.title())
        print("--- BODY (first 2500) ---")
        print(page.inner_text("body")[:2500])

        items = page.evaluate(MENU_JS)
        seen, uniq = set(), []
        for it in items:
            k = (it["text"], it["href"])
            if k not in seen:
                seen.add(k)
                uniq.append(it)
        (OUT / "chrome_menu.json").write_text(json.dumps(uniq, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"--- MENU ({len(uniq)}) ---")
        for it in uniq[:200]:
            print(f"  {it['text'][:34]:36s} {it['href'][:56]:58s} {it['cls'][:26]}")

        (OUT / "chrome_page.html").write_text(page.content(), encoding="utf-8")
        page.screenshot(path=str(OUT / "chrome_page.png"))
        print("shot:", OUT / "chrome_page.png")
        ctx.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--path", default="/erp/")
    ap.add_argument("--profile", default="Default")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    if args.scan:
        scan()
    else:
        probe(args.path, args.profile, args.headless)


if __name__ == "__main__":
    main()
