"""拼多多官方 ERP 订单列表同源 fetch 封装（/escort/order/list）。

设计原则：
1. 必须在已打开的 ERP 对应页面上下文内通过 ``page.evaluate(fetch)`` 执行，
   让页面自身的 SDK 自动附加 ``anti-content`` 签名与同源 Cookie。
2. 翻页之间保留 200~400ms 节流间隔（默认 300ms），避免触发「操作太过频繁」。
3. 保留原 DOM 抓取脚本作为兜底：本模块任一环节失败时，调用方应平滑回退到 DOM 路径。
4. 可通过环境变量 ``PINDUODUO_ERP_USE_FETCH_API=0`` 全局关闭，直接走 DOM 路径。
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from playwright.sync_api import Page

from utils.logger import get_logger

logger = get_logger('PinduoduoErpOrderApi')

ERP_ORDER_LIST_API = '/escort/order/list'
DEFAULT_PAGE_SIZE = 1000
DEFAULT_THROTTLE_MS = 300
DEFAULT_MAX_PAGES = 20

# 页面内同源 fetch：自动携带 credentials: 'include'，由页面 SDK 注入 anti-content
_FETCH_ORDERS_JS = r"""
async (args) => {
  const { apiPath, basePayload, pageSize, maxPages, throttleMs, stopBeforeDate } = args;
  const out = { ok: false, items: [], total: null, pages: 0, errors: [] };
  const seen = new Set();
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const pause = Math.max(0, Number(throttleMs) || 0);
  const limitPages = Math.max(1, Number(maxPages) || 20);
  const size = Math.max(1, Number(pageSize) || 1000);
  const cutoff = stopBeforeDate ? String(stopBeforeDate).slice(0, 10) : '';

  let page = 1;
  while (page <= limitPages) {
    const payload = Object.assign({}, basePayload || {}, {
      page,
      pageSize: size,
    });
    let data = null;
    try {
      const resp = await fetch(apiPath, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        credentials: 'include',
      });
      if (!resp.ok) {
        out.errors.push(`page${page}: HTTP ${resp.status}`);
        break;
      }
      data = await resp.json();
    } catch (e) {
      out.errors.push(`page${page}: ${String(e).slice(0, 120)}`);
      break;
    }

    if (!data || data.errorCode !== 20000) {
      const code = data ? data.errorCode : 'null';
      const msg = data ? (data.errorMsg || data.message || '') : 'empty response';
      out.errors.push(`page${page}: code=${code} ${String(msg).slice(0, 120)}`);
      break;
    }

    const res = data.result || {};
    const list = Array.isArray(res.list) ? res.list : [];
    const total = res.total != null ? Number(res.total) : null;
    if (total != null && Number.isFinite(total)) {
      out.total = total;
    }

    let added = 0;
    let sawOlder = false;
    let prevShip = '';
    let sortedDesc = true;
    for (const item of list) {
      const st = String(item.shippingTime || '').slice(0, 10);
      if (cutoff && st) {
        if (prevShip && st > prevShip) sortedDesc = false;
        prevShip = st;
        if (st < cutoff) sawOlder = true;
      }
      const key = String(
        item.orderId || item.decryptPlatformOrderSn || item.orderSn || ''
      );
      if (key) {
        if (seen.has(key)) continue;
        seen.add(key);
      }
      out.items.push(item);
      added += 1;
    }

    out.pages = page;
    if (list.length === 0) break;
    if (cutoff && sawOlder && sortedDesc) break;
    if (out.total != null && out.items.length >= out.total) break;
    if (list.length < size && added === 0) break;

    page += 1;
    if (pause > 0 && page <= limitPages) {
      await sleep(pause);
    }
  }

  out.ok = out.errors.length === 0;
  return out;
}
"""


def is_fetch_api_enabled() -> bool:
    """是否启用页面内 fetch 直连（默认开启，设为 0/false/off 回退 DOM）。"""
    raw = (os.getenv('PINDUODUO_ERP_USE_FETCH_API') or '1').strip().lower()
    return raw not in ('0', 'false', 'no', 'off')


def _strip_img_query(url: str) -> str:
    if not url or url.startswith('data:'):
        return url
    return re.sub(r'[?#].*$', '', url)


def _format_amount_fen(value: Any) -> str:
    if value is None or value == '':
        return ''
    try:
        yuan = float(value) / 100.0
    except (TypeError, ValueError):
        return ''
    return f'¥{yuan:.2f}'


def _build_base_payload(
    *,
    order_status: str,
    is_print_tracking: Optional[bool] = None,
    order_by: str = 'promiseShippingTime-orderId',
    asc_or_desc: str = 'ASC',
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        'mallIdList': [],
        'note': '',
        'systemOrPlatformOrderSn': '',
        'trackingNumber': '',
        'receiverName': '',
        'recipientInformationType': 'default',
        'shippingUserType': '',
        'skuNumberTypeList': [],
        'giftTypes': [],
        'orderType': '',
        'createType': '',
        'shippingIdList': [],
        'printTemplateIdList': [],
        'orderStatus': order_status,
        'orderExceptionIdList': [],
        'isNoticePlatformShipped': None,
        'isOrderGoodsRefund': None,
        'isPrintTracking': is_print_tracking,
        'hasTrackingNumber': None,
        'isWaybillCheck': None,
        'isWaybillWeight': None,
        'isPrintTakeGoods': None,
        'isConsolidate': None,
        'isPrintDispatch': None,
        'isPrintPicking': None,
        'isLikeAddress': True,
        'configAddressInfoList': [],
        'addressKeyList': [],
        'addressInfoList': [],
        'skuIdList': [],
        'platformSkuIdList': [],
        'warehouseId': '',
        'goodsIdList': [],
        'platformGoodsIdList': [],
        'orderFlagIdList': [],
        'goodsContainsType': 1,
        'orderBy': order_by,
        'ascOrDesc': asc_or_desc,
        'isSearchSplitGroupSku': True,
    }
    if extra:
        payload.update(extra)
    return payload


def _map_goods_list(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw_goods = item.get('orderGoodsList') or []
    goods: List[Dict[str, Any]] = []
    for g in raw_goods:
        if not isinstance(g, dict):
            continue
        img_raw = str(g.get('imageUrl') or g.get('platformImageUrl') or '').strip()
        title = str(g.get('goodsName') or g.get('platformGoodsName') or '').strip()
        spec = str(g.get('skuName') or g.get('platformSkuName') or '').strip()
        qty_raw = g.get('goodsNumber')
        if qty_raw is None:
            qty_raw = g.get('quantity')
        try:
            qty = int(qty_raw or 0)
        except (TypeError, ValueError):
            qty = 0
        raw_text = ' '.join(p for p in (title, spec, f'x{qty}' if qty else '') if p)
        goods.append({
            'imgSrc': _strip_img_query(img_raw),
            'title': title,
            'spec': spec,
            'qty': qty,
            'rawText': raw_text,
        })
    return goods


def _merchant_receive_fen(item: Dict[str, Any]) -> Any:
    """商家实收（分）。

    ERP 页「实收」对应 ``orderAmount``：商品金额减去店铺优惠，平台优惠仍计入商家收入。
    ``payAmount`` 是买家实付，平台优惠会把它压低，不能当作实收。
    """
    amount_raw = item.get('orderAmount')
    if amount_raw is None:
        amount_raw = item.get('payAmount')
    return amount_raw


def _extract_order_no(item: Dict[str, Any]) -> str:
    sn = str(item.get('decryptPlatformOrderSn') or '').strip()
    if sn:
        return sn
    for g in item.get('orderGoodsList') or []:
        if isinstance(g, dict):
            g_sn = str(g.get('platformOrderSn') or '').strip()
            if g_sn:
                return g_sn
    return str(item.get('orderSn') or '').strip()


def map_audit_item_to_row(item: Dict[str, Any]) -> Dict[str, Any]:
    """将 /escort/order/list 单条记录映射为待审核列表行结构。"""
    return {
        'orderNo': _extract_order_no(item),
        'shopName': str(item.get('mallName') or '').strip(),
        'actualAmount': _format_amount_fen(_merchant_receive_fen(item)),
        'goods': _map_goods_list(item),
    }


def map_delivering_item_to_row(item: Dict[str, Any]) -> Dict[str, Any]:
    """将 /escort/order/list 单条记录映射为待发货列表行结构。"""
    goods = [
        {
            'imgSrc': g['imgSrc'],
            'title': g['title'],
            'spec': g['spec'],
            'qty': g['qty'],
        }
        for g in _map_goods_list(item)
    ]
    return {
        'orderNo': _extract_order_no(item),
        'goods': goods,
    }


def map_delivered_item_to_row(item: Dict[str, Any]) -> Dict[str, Any]:
    """将 /escort/order/list 单条记录映射为已发货列表行结构。"""
    goods = _map_goods_list(item)
    shipping_name = str(item.get('shippingName') or '').strip()
    tracking_no = str(item.get('trackingNumber') or '').strip()
    express = ' '.join(p for p in (shipping_name, tracking_no) if p)
    goods_cell_text = ' | '.join(g['rawText'] for g in goods if g.get('rawText'))
    is_printed = bool(item.get('isPrintTracking'))
    return {
        'orderNo': _extract_order_no(item),
        'erpOrderNo': str(item.get('orderSn') or '').strip(),
        'goods': goods,
        'goodsCellText': goods_cell_text,
        'imgUrl': goods[0]['imgSrc'] if goods else '',
        'express': express,
        'shippingTime': str(item.get('shippingTime') or '').strip(),
        'printStatus': '已打印快递单' if is_printed else '未打印快递单',
        'shopName': str(item.get('mallName') or '').strip(),
        'actualAmount': _format_amount_fen(_merchant_receive_fen(item)),
        'orderStatus': str(item.get('orderStatus') or item.get('finalStatus') or '').strip(),
    }


def _run_fetch(
    page: Page,
    *,
    order_status: str,
    is_print_tracking: Optional[bool] = None,
    page_size: int = DEFAULT_PAGE_SIZE,
    max_pages: int = DEFAULT_MAX_PAGES,
    throttle_ms: int = DEFAULT_THROTTLE_MS,
    order_by: str = 'promiseShippingTime-orderId',
    asc_or_desc: str = 'ASC',
    stop_before_date: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    base_payload = _build_base_payload(
        order_status=order_status,
        is_print_tracking=is_print_tracking,
        order_by=order_by,
        asc_or_desc=asc_or_desc,
        extra=extra,
    )
    raw = page.evaluate(_FETCH_ORDERS_JS, {
        'apiPath': ERP_ORDER_LIST_API,
        'basePayload': base_payload,
        'pageSize': int(page_size),
        'maxPages': int(max_pages),
        'throttleMs': int(throttle_ms),
        'stopBeforeDate': stop_before_date or '',
    })
    if not isinstance(raw, dict):
        return {
            'ok': False,
            'items': [],
            'total': None,
            'pages': 0,
            'errors': [f'unexpected evaluate result: {type(raw).__name__}'],
        }
    return raw


def fetch_pending_audit_via_api(
    page: Page,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
    throttle_ms: int = DEFAULT_THROTTLE_MS,
) -> Dict[str, Any]:
    """在 /erp/order/audit 页面内通过 fetch 拉取待审核订单（WAIT_CHECK）。"""
    raw = _run_fetch(
        page,
        order_status='WAIT_CHECK',
        page_size=page_size,
        throttle_ms=throttle_ms,
    )
    if not raw.get('ok'):
        return {
            'ok': False,
            'errors': raw.get('errors') or ['fetch failed'],
            'rows': [],
        }
    items = raw.get('items') or []
    rows = [map_audit_item_to_row(it) for it in items if isinstance(it, dict)]
    return {
        'ok': True,
        'rows': rows,
        'count': len(rows),
        'total': raw.get('total'),
        'pages': raw.get('pages', 1),
        'source': 'erp_fetch_api',
    }


def fetch_delivering_list_via_api(
    page: Page,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
    throttle_ms: int = DEFAULT_THROTTLE_MS,
) -> Dict[str, Any]:
    """在 /erp/order/delivering 页面内拉取待打印列表。

    待发货页当前表格对应 ``orderStatus=CHECKED``（已审核、尚未打单）。
    ``WAIT_SHIP`` 会把历史未发货单一起拉回来，和页面上的待打印列表对不上。
    """
    raw = _run_fetch(
        page,
        order_status='CHECKED',
        page_size=page_size,
        throttle_ms=throttle_ms,
    )
    if not raw.get('ok'):
        return {
            'ok': False,
            'errors': raw.get('errors') or ['fetch failed'],
            'rows': [],
        }
    items = raw.get('items') or []
    rows = [map_delivering_item_to_row(it) for it in items if isinstance(it, dict)]
    rows = [r for r in rows if r.get('orderNo')]
    return {
        'ok': True,
        'rows': rows,
        'count': len(rows),
        'total': raw.get('total'),
        'pages': raw.get('pages', 1),
        'source': 'erp_fetch_api',
    }


def fetch_delivered_today_printed_via_api(
    page: Page,
    *,
    only_printed: bool = True,
    today_str: Optional[str] = None,
    page_size: int = DEFAULT_PAGE_SIZE,
    throttle_ms: int = DEFAULT_THROTTLE_MS,
) -> Dict[str, Any]:
    """在 /erp/order/delivered 页面内通过 fetch 拉取今日已发货订单。

    注意：仅用于默认的「发货时间 / 今天」筛选。若调用方传入自定义时间类型或日期，
    应走原 DOM 筛选脚本以保证筛选语义完全一致。
    """
    target_date = today_str or datetime.now().strftime('%Y-%m-%d')
    is_print = True if only_printed else None
    raw = _run_fetch(
        page,
        order_status='SHIPPED',
        is_print_tracking=is_print,
        page_size=page_size,
        throttle_ms=throttle_ms,
        order_by='shippingTime-orderId',
        asc_or_desc='DESC',
        stop_before_date=target_date,
    )
    if not raw.get('ok'):
        return {
            'ok': False,
            'errors': raw.get('errors') or ['fetch failed'],
            'rows': [],
        }
    items = raw.get('items') or []
    all_rows = [map_delivered_item_to_row(it) for it in items if isinstance(it, dict)]
    today_rows = [
        r for r in all_rows
        if (r.get('shippingTime') or '').startswith(target_date)
    ]
    return {
        'ok': True,
        'rows': today_rows,
        'count': len(today_rows),
        'total': len(today_rows),
        'api_total': raw.get('total'),
        'pages': raw.get('pages', 1),
        'source': 'erp_fetch_api',
    }
