# -*- coding: utf-8 -*-
"""启动带 CDP 调试端口的 Chromium（可被 REA 接管分析）。

使用如意助手的登录态 profile 副本，独立目录，不影响正在运行的助手。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
POOL_PROFILE = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
PROFILE = ROOT / "tmp" / "rea" / "cdp-profile"
PORT = 9333

sys.path.insert(0, str(ROOT / "src"))
from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402


def main() -> None:
    shutil.rmtree(PROFILE, ignore_errors=True)
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        POOL_PROFILE, PROFILE,
        ignore=shutil.ignore_patterns("GrShaderCache", "ShaderCache", "*Cache*", "Crashpad"),
    )

    exe = next((str(p) for p in (ROOT / "playwright_drivers").glob("chromium-*/chrome-win64/chrome.exe")), None)
    print("exe:", exe)

    proc = subprocess.Popen([
        exe,
        f"--remote-debugging-port={PORT}",
        f"--user-data-dir={PROFILE}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--disable-web-security",
        "--disable-site-isolation-trials",
        "--start-maximized",
        "https://mms.pinduoduo.com/erp/order/audit",
    ])
    print("pid:", proc.pid)

    for i in range(40):
        time.sleep(1)
        try:
            r = requests.get(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
            if r.ok:
                print("CDP ready:", r.json().get("Browser"))
                break
        except Exception:
            continue
    else:
        print("CDP 未就绪")
        return

    time.sleep(10)
    targets = requests.get(f"http://127.0.0.1:{PORT}/json/list", timeout=5).json()
    for t in targets:
        if t.get("type") == "page":
            print(f"  target: {t.get('id')}  {t.get('title','')[:40]}  {t.get('url','')[:90]}")


if __name__ == "__main__":
    main()
