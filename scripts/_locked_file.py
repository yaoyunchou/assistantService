# -*- coding: utf-8 -*-
"""临时：用共享读写方式复制 Chrome 的 Cookies 文件（避免 WinError 32）。

Chrome 运行时以独占/共享方式锁定 Cookies，普通 copy2 会失败，
这里用 CreateFileW 指定 FILE_SHARE_READ|WRITE|DELETE 打开后读取。
"""
from __future__ import annotations

import ctypes
import shutil
import sqlite3
import tempfile
from ctypes import wintypes
from pathlib import Path
from typing import List


def copy_locked_file(src: Path, dst: Path) -> None:
    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x1
    FILE_SHARE_WRITE = 0x2
    FILE_SHARE_DELETE = 0x4
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80

    CreateFileW = ctypes.windll.kernel32.CreateFileW
    CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    CreateFileW.restype = wintypes.HANDLE
    ReadFile = ctypes.windll.kernel32.ReadFile
    CloseHandle = ctypes.windll.kernel32.CloseHandle

    INVALID = wintypes.HANDLE(-1).value
    h = CreateFileW(
        str(src), GENERIC_READ,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        None, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None,
    )
    if h == INVALID:
        raise ctypes.WinError()
    try:
        chunks: List[bytes] = []
        buf = ctypes.create_string_buffer(1024 * 128)
        read = wintypes.DWORD()
        while True:
            ok = ReadFile(h, buf, len(buf), ctypes.byref(read), None)
            if not ok:
                raise ctypes.WinError()
            if read.value == 0:
                break
            chunks.append(buf.raw[: read.value])
        dst.write_bytes(b"".join(chunks))
    finally:
        CloseHandle(h)


def read_cookies_lenient(cookies_file: Path, sql: str, params: tuple = ()):
    """复制到临时文件后用 sqlite 读取，返回 row list（sqlite3.Row）。"""
    tmpdir = Path(tempfile.mkdtemp(prefix="ck_"))
    tmp = tmpdir / "Cookies"
    try:
        try:
            copy_locked_file(cookies_file, tmp)
        except Exception:
            shutil.copy2(cookies_file, tmp)
        conn = sqlite3.connect(str(tmp))
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return rows
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
