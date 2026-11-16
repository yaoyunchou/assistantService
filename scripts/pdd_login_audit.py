"""登录审计查询工具。

用法：
    python scripts/pdd_login_audit.py              # 最近 7 天汇总 + 今日节流状态
    python scripts/pdd_login_audit.py --days 3     # 最近 3 天
    python scripts/pdd_login_audit.py --events 80  # 附带最近 80 条原始事件
    python scripts/pdd_login_audit.py --reset      # 清空审计文件（危险，仅调试用）

为什么要有这个工具
------------------
拼多多把"同一账号短时间内多次密码登录"判定为异常登录。历史上一轮批量脚本
会在几小时内触发二十余次账号密码登录，导致风控。现在登录前会先查审计，
超过每日上限或间隔不足就跳过，回退扫码。

统计口径：以 `password_login_attempt` 事件计数——它只在**真正点了登录按钮之前**写入，
不含仅打开登录页、切换到账号登录 Tab 等未提交动作。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))


def main() -> int:
    ap = argparse.ArgumentParser(description='拼多多账号密码登录审计')
    ap.add_argument('--days', type=int, default=7, help='统计最近 N 天，默认 7')
    ap.add_argument('--events', type=int, default=0, help='附带最近 N 条原始事件')
    ap.add_argument('--reset', action='store_true', help='清空审计文件')
    args = ap.parse_args()

    from spider.pinduoduo import login_audit

    path = login_audit._audit_path()
    print(f'审计文件: {path}')

    if args.reset:
        if path.exists():
            backup = path.with_suffix(path.suffix + '.bak')
            path.replace(backup)
            print(f'已清空（备份到 {backup}）')
        else:
            print('文件不存在，无需清空')
        return 0

    summary = login_audit.summarize(days=args.days)
    print(f'\n=== 最近 {args.days} 天 ===')
    if not summary['per_day']:
        print('  无记录')
    for day, stats in summary['per_day'].items():
        attempts = stats.get('password_login_attempt:submitted', 0)
        success = stats.get('password_login_success:ok', 0)
        failed = stats.get('password_login_failed:failed', 0)
        blocked = stats.get('password_login_blocked:blocked', 0)
        flag = ' ⚠️ 超限' if attempts > 1 else ''
        print(f'  {day}  提交 {attempts} 次 | 成功 {success} | 失败 {failed} | 被拦 {blocked}{flag}')

    gate = login_audit.check_login_allowed()
    print('\n=== 今日节流状态 ===')
    print(f'  允许登录: {gate["allowed"]}')
    print(f'  今日已提交: {gate["used_today"]} / 上限 {gate["limit"] or "不限"}')
    if not gate['allowed']:
        print(f'  原因: {gate["reason"]}')
        print(f'  建议等待: {gate["retry_after_seconds"]} 秒')

    if args.events:
        events = login_audit.read_events(limit=args.events)
        print(f'\n=== 最近 {len(events)} 条事件 ===')
        for e in events:
            print(f'  {e.get("ts")}  {e.get("event"):26s} {e.get("outcome"):9s} '
                  f'{(e.get("reason") or "")[:60]}')

    print(f'\n总计 {summary["total_events"]} 条事件')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
