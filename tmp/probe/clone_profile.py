# -*- coding: utf-8 -*-
"""把 Chrome Default profile 的必要子集复制到独立 user-data-dir，用于 CDP 接管。

只复制接管 ERP 必需的部分，跳过体积巨大的 Service Worker / IndexedDB 缓存。
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

SRC = Path(r"C:\Users\yao\AppData\Local\Google\Chrome\User Data")
DST = Path(r"C:\Users\yao\AppData\Local\Temp\cursor-cdp-profile")

DIRS = ["Network", "Local Storage", "Session Storage", "Sync Data"]
FILES = ["Preferences", "Secure Preferences"]


def copy_tree(src: Path, dst: Path) -> int:
    total = 0
    if not src.exists():
        return 0
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        tgt = dst / rel
        tgt.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(f, tgt)
            total += 1
        except Exception as e:  # noqa: BLE001
            print(f"  skip {rel}: {e}")
    return total


def main() -> None:
    t0 = time.time()
    if DST.exists():
        shutil.rmtree(DST, ignore_errors=True)
    (DST / "Default").mkdir(parents=True, exist_ok=True)

    # Local State 在 User Data 根目录，含 os_crypt 密钥
    ls = SRC / "Local State"
    if ls.is_file():
        try:
            shutil.copy2(ls, DST / "Local State")
            print("copied Local State")
        except Exception as e:  # noqa: BLE001
            print("Local State copy failed:", e)

    for name in DIRS:
        n = copy_tree(SRC / "Default" / name, DST / "Default" / name)
        print(f"dir {name}: {n} files")
    for name in FILES:
        s = SRC / "Default" / name
        if s.is_file():
            try:
                shutil.copy2(s, DST / "Default" / name)
                print(f"file {name}: ok")
            except Exception as e:  # noqa: BLE001
                print(f"file {name}: fail {e}")

    print(f"done in {time.time() - t0:.1f}s -> {DST}")


if __name__ == "__main__":
    main()
