# -*- coding: utf-8 -*-
"""检查项目浏览器池 profile 里的拼多多登录态。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from spider.pinduoduo import pdd_desktop_cookies as ck  # noqa: E402

PROFILE_DIR = Path(r"C:\Users\yao\AppData\Local\如意助手\browser_data")


def main() -> None:
    key = ck._get_master_key(PROFILE_DIR)
    print("master key ok")
    rows = ck._read_profile_cookies(PROFILE_DIR, "Default", key, host_filter="pinduoduo.com")
    print("pinduoduo cookies:", len(rows))
    for r in rows:
        print(f"  {r['domain']:26s} {r['name']:20s} len={len(r['value']):4d} exp={r['expires']:.0f}")
        if r["name"] in ("mms_b84d1838", "JSESSIONID", "PASS_ID"):
            print(f"      value={r['value'][:120]!r}")


if __name__ == "__main__":
    main()
