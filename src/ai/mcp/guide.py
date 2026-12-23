"""读取给智能体的安装与使用说明。"""
from __future__ import annotations

import sys
from pathlib import Path

_FALLBACK = (
    "如意助手局域网 MCP：先启动如意助手，再用 Streamable HTTP 连接日志里的 "
    "http://<局域网IP>:8890/mcp ，不要登录，不要新开浏览器。"
    "本应用接口用 list_app_apis 和 call_app_api；页面内接口用 browser_request。"
)


def load_usage_guide() -> str:
    """优先读包内 guide.md，打包后也从解压目录找。"""
    names = [Path(__file__).resolve().parent / "guide.md"]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        names.append(Path(meipass) / "ai" / "mcp" / "guide.md")
    for path in names:
        try:
            if path.is_file():
                text = path.read_text(encoding="utf-8").strip()
                if text:
                    return text
        except OSError:
            continue
    return _FALLBACK
