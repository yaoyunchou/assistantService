"""店铺商品下架执行器（Playwright → ERP 商品管理页）。

结构与 ``spider/goofish/flows/manage_items.py`` 一致：加载脚本 → 注入 → 读结果 → 记步骤日志。

**为什么必须走页面而不是接口**：
ERP 的下架按钮走的是带 ``anti-content`` 动态签名的内部接口，纯 HTTP 直连不可行
（见 `docs/modules/pinduoduo/拼多多ERP-能力地图.md` §5.3）。页面内点击是唯一稳健解。

**四道保险**（缺一不可，全部来自「下架不可逆、直接影响营收」这个前提）：

1. ``PINDUODUO_GOODS_SYNC_APPLY``：全局开关，为 False 时本模块**根本不会被调用**
   （调用方 `inventory_goods_sync_execute` 会先检查）。
2. 店铺白名单：非白名单店铺的商品一律跳过。
3. 单次上限：超过 ``PINDUODUO_GOODS_SYNC_MAX_PER_RUN`` 直接拒绝，不做截断执行
   （截断会让「跑了两批」变成隐式行为，容易误判）。
4. 近期有单保护：由决策引擎在生成计划时完成；本模块只执行「计划里标记为可执行」的条目。

**幂等**：每个商品执行前先看页面当前状态，已是下架则跳过，不重复点。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from config import Config
from utils.logger import get_logger

logger = get_logger('PinduoduoGoodsOffSale')

TZ_SH = timezone(timedelta(hours=8))

GOODS_PAGE_URL = 'https://mms.pinduoduo.com/erp/goods/platform-goods'

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / 'scripts' / 'pdd-goods-offsale.js'

# 注入并执行的包装：把参数塞到 window，再跑脚本全文
_EVAL_WRAPPER = """
async (args) => {
  window.__PDD_OFFSALE_IDS = args.ids;
  window.__PDD_OFFSALE_CONFIRM = args.confirm === true;
  window.__PDD_OFFSALE_SHOPS = args.shops || [];
  window.__PDD_OFFSALE_MAX = args.max || 20;
  const run = new Function('return ' + args.source);
  return await run();
}
"""


class OffSaleError(Exception):
    """下架前置校验失败（配置/白名单/上限）。"""


def _load_script() -> str:
    """读取脚本全文并去掉文件头注释（页面里用 new Function 执行）。"""
    raw = _SCRIPT_PATH.read_text(encoding='utf-8')
    raw = raw.lstrip('\ufeff')
    raw = re.sub(r'^/\*[\s\S]*?\*/\s*', '', raw, count=1)
    return raw.strip()


def allowed_shops() -> List[str]:
    raw = getattr(Config, 'PINDUODUO_GOODS_SYNC_ALLOWED_SHOPS', '') or ''
    return [s.strip() for s in str(raw).replace('，', ',').split(',') if s.strip()]


def apply_enabled() -> bool:
    return bool(getattr(Config, 'PINDUODUO_GOODS_SYNC_APPLY', False))


def max_per_run() -> int:
    try:
        return max(1, int(getattr(Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 20) or 20))
    except (TypeError, ValueError):
        return 20


def precheck(
    targets: Sequence[Dict[str, Any]],
    *,
    confirm: bool,
    allowed: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """执行前的硬校验。返回 ``{'ok': bool, 'blocked': [...], 'usable': [...]}``。

    ``targets`` 每项至少含 ``goods_id`` 与 ``shop``。
    """
    shops = list(allowed) if allowed is not None else allowed_shops()
    limit = max_per_run()

    blocked: List[Dict[str, Any]] = []
    usable: List[Dict[str, Any]] = []
    seen = set()

    for t in targets:
        gid = str(t.get('goods_id') or '').strip()
        shop = str(t.get('shop') or '').strip()
        item = {'goods_id': gid, 'shop': shop, 'name': t.get('name') or '', 'spu_id': t.get('spu_id') or ''}

        if not gid:
            blocked.append({**item, 'reason': '缺少 goods_id'})
            continue
        if gid in seen:
            blocked.append({**item, 'reason': '重复的商品ID'})
            continue
        if shops and shop not in shops:
            blocked.append({**item, 'reason': f'店铺不在白名单（{shop or "空"}）'})
            continue
        seen.add(gid)
        usable.append(item)

    if len(usable) > limit:
        # 超上限直接拒绝，不做隐式截断
        return {
            'ok': False,
            'error': (
                f'待下架 {len(usable)} 个，超过单次上限 {limit}。'
                '请拆分执行，或调整 PINDUODUO_GOODS_SYNC_MAX_PER_RUN。'
            ),
            'blocked': blocked,
            'usable': usable,
        }

    if confirm and not apply_enabled():
        return {
            'ok': False,
            'error': (
                '执行开关未开启（PINDUODUO_GOODS_SYNC_APPLY=False）。'
                '确认要真正下架时请在 .env 设为 1 并重启。'
            ),
            'blocked': blocked,
            'usable': usable,
        }

    return {'ok': True, 'blocked': blocked, 'usable': usable}


def run_offsale(
    page,
    targets: Sequence[Dict[str, Any]],
    *,
    confirm: bool = False,
    allowed: Optional[Sequence[str]] = None,
    timeout_ms: int = 90_000,
) -> Dict[str, Any]:
    """在已打开的 ERP 页面上执行下架。

    Args:
        page: Playwright Page（由调用方负责登录态与可见性）
        targets: ``[{'goods_id': '1014468726352', 'shop': '大鱼精选数码', 'name': '...'}]``
        confirm: ``False`` = 只定位演练，不点「下架」
        allowed: 店铺白名单（None 则读 Config）
        timeout_ms: 页面导航与脚本执行超时

    Returns:
        ``{success, apply, dry_run, offline, skipped, failed, blocked, page_url, log, error}``
    """
    pre = precheck(targets, confirm=confirm, allowed=allowed)
    base: Dict[str, Any] = {
        'apply': confirm,
        'dry_run': not confirm,
        'offline': [],
        'skipped': [],
        'failed': [],
        'blocked': pre.get('blocked') or [],
        'log': [],
    }
    if not pre.get('ok'):
        return {**base, 'success': False, 'error': pre.get('error')}

    usable = pre.get('usable') or []
    if not usable:
        return {**base, 'success': False, 'error': '没有可执行的商品（全部被前置校验拦下）'}

    ids = [u['goods_id'] for u in usable]
    shops = sorted({u['shop'] for u in usable if u.get('shop')})

    logger.info(
        '下架开始: %d 个商品, confirm=%s, shops=%s, ids=%s',
        len(ids), confirm, shops, ids,
    )

    try:
        # 1) 进商品管理页（已在则复用）
        if GOODS_PAGE_URL not in (page.url or ''):
            page.goto(GOODS_PAGE_URL, wait_until='domcontentloaded', timeout=timeout_ms)
            page.wait_for_timeout(9000)
        else:
            page.wait_for_timeout(3000)

        # 2) 登录态检查：**以「能否看到商品表格」为准**，不要只看有没有「登录」字样
        #    （实测页面里可能同时有个「扫码」帮助入口，按关键词判会误报）
        try:
            body_text = page.inner_text('body') or ''
        except Exception:
            body_text = ''
        has_table = ('商品信息' in body_text) or ('销售状态' in body_text)
        has_login_form = ('账号登录' in body_text and '扫码' in body_text) or '请使用拼多多APP扫码登录' in body_text
        if not has_table and has_login_form:
            return {
                **base,
                'success': False,
                'page_url': page.url,
                'error': '拼多多 ERP 未登录（页面出现登录表单），请先在助手内扫码登录后再执行',
            }
        if not has_table:
            return {
                **base,
                'success': False,
                'page_url': page.url,
                'error': (
                    '未能确认已进入「店铺商品管理」页（未看到商品表格）。'
                    '可能原因：未登录、页面结构变化、或浏览器未正常启动。'
                ),
                'page_body_head': body_text[:300],
            }

        # 3) 注入并执行
        source = _load_script()
        result = page.evaluate(
            _EVAL_WRAPPER,
            {
                'ids': ids,
                'confirm': confirm,
                'shops': shops,
                'max': max_per_run(),
                'source': source,
            },
        )

        if not isinstance(result, dict):
            return {**base, 'success': False, 'page_url': page.url,
                    'error': f'脚本返回异常: {result!r}'}

        merged = {
            **base,
            **result,
            'blocked': (base.get('blocked') or []) + (result.get('blocked') or []),
            'page_url': page.url,
        }
        merged['log'] = (result.get('log') or []) + [
            f'[前置拦截] {b.get("goods_id") or "-"}: {b.get("reason")}' for b in base.get('blocked') or []
        ]

        logger.info(
            '下架结束: success=%s offline=%d skipped=%d failed=%d',
            merged.get('success'), len(merged.get('offline') or []),
            len(merged.get('skipped') or []), len(merged.get('failed') or []),
        )
        return merged
    except Exception as e:
        logger.exception('下架执行异常: %s', e)
        return {**base, 'success': False, 'page_url': getattr(page, 'url', ''), 'error': str(e)}


def summarize(result: Dict[str, Any]) -> str:
    """把结果压成一行摘要，供飞书通知/任务日志使用。"""
    mode = '实跑' if result.get('apply') else '演练'
    off = result.get('offline') or []
    ok_cnt = sum(1 for x in off if x.get('verified') or not x.get('dryRun'))
    return (
        f"[{mode}] 下架成功 {ok_cnt}，跳过 {len(result.get('skipped') or [])}，"
        f"失败 {len(result.get('failed') or [])}，前置拦截 {len(result.get('blocked') or [])}"
        + (f"；错误：{result.get('error')}" if result.get('error') else '')
    )


def now_iso() -> str:
    return datetime.now(tz=TZ_SH).isoformat(timespec='seconds')


__all__ = [
    'GOODS_PAGE_URL',
    'OffSaleError',
    'allowed_shops',
    'apply_enabled',
    'max_per_run',
    'now_iso',
    'precheck',
    'run_offsale',
    'summarize',
]
