"""拼多多账号密码登录的审计日志与节流。

背景
----
`PinduoduoClient.login_with_account()` 只要页面停在登录页就会提交一次账号密码，
而订单页/ERP 页被重定向、前端「重新登录」「刷新二维码」、各种采集脚本新建浏览器上下文
都会命中这条路径。历史上一轮批量脚本会在几小时内触发二十余次密码登录，
被拼多多判定为异常登录并触发风控。

本模块提供两件事：
1. **审计日志**：每次「准备登录 / 实际提交 / 成功 / 失败 / 被节流」都落盘为 JSONL，
   便于事后统计"某天登录了几次、为什么"。
2. **节流**：同一自然日最多 N 次密码登录 + 两次之间最小间隔，
   超限时直接跳过并回退扫码，不再提交密码。

日志位置
--------
默认 `%LOCALAPPDATA%\\如意助手\\pdd_login_audit.jsonl`，可用
`PDD_LOGIN_AUDIT_PATH` 或 `Config.PDD_LOGIN_AUDIT_PATH` 覆盖。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from utils.logger import get_logger

logger = get_logger('PddLoginAudit')

_APP_DIR_NAME = '如意助手'
_AUDIT_FILE_NAME = 'pdd_login_audit.jsonl'


def _audit_path() -> Path:
    """解析审计日志路径。"""
    try:
        from config import Config
        override = getattr(Config, 'PDD_LOGIN_AUDIT_PATH', None)
    except Exception:  # noqa: BLE001
        override = None
    if override:
        return Path(override)

    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return Path(base) / _APP_DIR_NAME / _AUDIT_FILE_NAME


def _now() -> datetime:
    return datetime.now()


def _today() -> str:
    return _now().strftime('%Y-%m-%d')


def write_event(
    event: str,
    *,
    outcome: str,
    reason: str = '',
    account: str = '',
    page_url: str = '',
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """追加一条登录审计事件（JSONL）。

    Args:
        event: 事件类型，如 `password_login_attempt` / `password_login_success` /
            `password_login_blocked` / `password_login_failed`
        outcome: 结果，如 `ok` / `blocked` / `failed` / `skipped`
        reason: 人类可读的原因（不包含密码）
    """
    record: Dict[str, Any] = {
        'ts': _now().isoformat(timespec='seconds'),
        'date': _today(),
        'event': event,
        'outcome': outcome,
        'reason': reason,
        'account': account,
        'page_url': (page_url or '')[:200],
        'pid': os.getpid(),
    }
    if extra:
        record.update(extra)

    path = _audit_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')
    except Exception as e:  # noqa: BLE001
        logger.warning("写登录审计日志失败(%s): %s", path, e)

    logger.info(
        "[登录审计] %s outcome=%s reason=%s account=%s",
        event, outcome, reason or '-', account or '-',
    )
    return record


def read_events(limit: int = 2000) -> list[Dict[str, Any]]:
    """读取审计日志（按写入顺序，最多 limit 条）。损坏行会被跳过。"""
    path = _audit_path()
    if not path.exists():
        return []
    out: list[Dict[str, Any]] = []
    with path.open('r', encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out[-limit:]


def _thresholds() -> tuple[int, int]:
    """返回 (每日上限, 最小间隔秒)。配置缺失时按 1 次 / 6 小时。"""
    try:
        from config import Config
        max_per_day = int(getattr(Config, 'PDD_ACCOUNT_LOGIN_MAX_PER_DAY', 1) or 0)
        min_gap = int(getattr(Config, 'PDD_ACCOUNT_LOGIN_MIN_GAP_SECONDS', 21600) or 0)
    except Exception:  # noqa: BLE001
        max_per_day, min_gap = 1, 21600
    return max(0, max_per_day), max(0, min_gap)


def check_login_allowed() -> Dict[str, Any]:
    """判断当前是否允许再提交一次密码登录。

    Returns:
        {
          'allowed': bool,
          'reason': str,              # 不允许时的原因
          'used_today': int,          # 今日已成功提交次数
          'limit': int,               # 每日上限（0=不限）
          'last_ts': str | None,      # 上次成功登录时间
          'retry_after_seconds': int, # 建议等待秒数（0 表示无限制）
        }
    """
    max_per_day, min_gap = _thresholds()

    if max_per_day == 0 and min_gap == 0:
        return {'allowed': True, 'reason': '', 'used_today': 0,
                'limit': 0, 'last_ts': None, 'retry_after_seconds': 0}

    today = _today()
    events = read_events()
    # 只有「真正提交了密码」的事件才计数：attempt 与 success 都算，但 attempt 已覆盖失败提交
    submits = [
        e for e in events
        if e.get('event') == 'password_login_attempt' and e.get('date') == today
    ]
    used_today = len(submits)

    last_success: Optional[datetime] = None
    for e in reversed(events):
        if e.get('event') in ('password_login_success', 'password_login_attempt'):
            try:
                last_success = datetime.fromisoformat(str(e.get('ts')))
            except Exception:  # noqa: BLE001
                last_success = None
            if last_success:
                break

    retry_after = 0
    if max_per_day and used_today >= max_per_day:
        reason = f'今日密码登录已达上限 {max_per_day} 次（已提交 {used_today} 次），跳过以免触发风控'
        # 等到明天零点
        tomorrow = (_now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        retry_after = int((tomorrow - _now()).total_seconds())
        return {'allowed': False, 'reason': reason, 'used_today': used_today,
                'limit': max_per_day, 'last_ts': last_success.isoformat() if last_success else None,
                'retry_after_seconds': retry_after}

    if min_gap and last_success:
        elapsed = (_now() - last_success).total_seconds()
        if elapsed < min_gap:
            wait = int(min_gap - elapsed)
            reason = (
                f'距上次密码登录仅 {int(elapsed)}s，未达到最小间隔 {min_gap}s，'
                f'跳过以免触发风控（还需等待约 {wait}s）'
            )
            return {'allowed': False, 'reason': reason, 'used_today': used_today,
                    'limit': max_per_day, 'last_ts': last_success.isoformat(),
                    'retry_after_seconds': wait}

    return {'allowed': True, 'reason': '', 'used_today': used_today,
            'limit': max_per_day,
            'last_ts': last_success.isoformat() if last_success else None,
            'retry_after_seconds': 0}


def summarize(days: int = 7) -> Dict[str, Any]:
    """统计最近 N 天每天的密码登录次数，便于排查风控。"""
    events = read_events()
    cutoff = (_now() - timedelta(days=days)).strftime('%Y-%m-%d')
    per_day: Dict[str, Dict[str, int]] = {}
    for e in events:
        d = str(e.get('date') or '')
        if not d or d < cutoff:
            continue
        slot = per_day.setdefault(d, {})
        key = f"{e.get('event')}:{e.get('outcome')}"
        slot[key] = slot.get(key, 0) + 1
    return {
        'audit_path': str(_audit_path()),
        'days': days,
        'per_day': dict(sorted(per_day.items())),
        'total_events': len(events),
    }
