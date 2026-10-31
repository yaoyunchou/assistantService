"""
通知去重（内存级，进程内有效）。

用于避免多个定时任务在同一时段连环推送相同的登录二维码 Webhook。
"""
from __future__ import annotations

import os
import time
from threading import Lock

_lock = Lock()
_last_login_qr_webhook: dict[str, float] = {}


def _cooldown_sec() -> int:
    try:
        from config import Config
        return max(0, int(getattr(Config, 'NOTIFY_LOGIN_COOLDOWN_SEC', 900)))
    except Exception:
        raw = (os.getenv('NOTIFY_LOGIN_COOLDOWN_SEC') or '900').strip() or '900'
        try:
            return max(0, int(raw))
        except ValueError:
            return 900


def reset_for_tests() -> None:
    """测试用：清空去重缓存。"""
    with _lock:
        _last_login_qr_webhook.clear()


def should_send_login_qr_webhook(source: str, *, force: bool = False) -> bool:
    """
    判断是否允许发送登录二维码 Webhook。

    force=True 时跳过去重（如用户手动点击「重新登录」）。
    """
    if force:
        return True
    cooldown = _cooldown_sec()
    if cooldown <= 0:
        return True
    key = f'{(source or "").strip().lower()}:login_qr'
    now = time.time()
    with _lock:
        last = _last_login_qr_webhook.get(key, 0.0)
        if now - last < cooldown:
            return False
        _last_login_qr_webhook[key] = now
        return True
