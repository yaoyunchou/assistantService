# -*- coding: utf-8 -*-
"""验证浏览器池 profile 的拼多多会话是否有效。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import requests  # noqa: E402

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

PROFILE_DIR = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def main() -> None:
    cookies = ck.get_playwright_cookies(user_data_dir=PROFILE_DIR, profile="Default")
    print("cookies:", len(cookies))
    s = requests.Session()
    for c in cookies:
        s.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))
    s.headers.update({
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://mms.pinduoduo.com/erp/",
    })
    for url in (
        "https://mms.pinduoduo.com/janus/api/user/info",
        "https://mms.pinduoduo.com/glide/v2/mms/user/info",
        "https://mms.pinduoduo.com/mangkhut/mms/user/info",
    ):
        r = s.get(url, timeout=20, allow_redirects=False)
        print(f"[{r.status_code}] {url}")
        print("   ", r.text[:300].replace("\n", " "))


if __name__ == "__main__":
    main()
