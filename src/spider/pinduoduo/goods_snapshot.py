"""店铺商品快照：直接调用拼多多 ERP 接口实时获取（不再依赖 Excel 导出）。

历史与取舍
----------
初版读的是商家后台「商品管理 → 导出」的 xlsx，理由是"导出批量、稳定、免频繁请求"。
实际用下来这条路径有三个硬伤：

1. **必须人工导出** —— 不导出就没有数据，页面只能报「找不到 xlsx」；
2. **按登录店铺隔离** —— 一次只能导一个店，9 个店要导 9 次再合并；
3. **取最新文件靠 mtime** —— 极易选到几天前的旧文件，计划基于过期数据。

现在改为直接调 ERP 侧接口，一次拿到全部店铺的商品列表。

数据口径（实测，勿改）
----------------------
- ``mallGoodsList`` 的 ``status`` 入参**不生效**：传 onSale 和 offSale 返回的记录集合
  并不互斥（实测 84 条在售全部包含在 100 条 offSale 里）。因此**不靠入参过滤**，
  一律拉全量后按记录里的 ``goodsStatus`` 字段判定。
- ``goodsStatus`` 取值：
  - ``onSale``   → 在售
  - ``soldOut``  → **已下架**（商家手动下架后的状态）→ 不算在架
  - ``delete`` / 其他 → 不在架

  实测分布（474 条 / 9 店）：``onSale`` 332、``soldOut`` 124、``delete`` 18。
  早期版本误把 ``soldOut`` 当在架，导致 124 个已下架商品被列为"待下架"，
  执行时才被 JS 以「已是下架状态」跳过，计划表严重失真。
- ``platformGoodsId`` 全表唯一，是店铺侧的**真正主键**（下架执行的目标）。
- ``platformGoodsOuterId``（商品编码）实测填充率极低，不能作对齐主键。
- 同一款货会铺到多个店铺，跨店同名常见，因此键必须带店铺维
  （``店铺\\x00商品ID``）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from utils.logger import get_logger

logger = get_logger('PinduoduoGoodsSnapshot')

# 接口返回字段 → 内部字段
F_SHOP_ID = 'mallId'
F_SHOP_NAME = 'mallName'
F_GOODS_ID = 'platformGoodsId'
F_NAME = 'platformGoodsName'
F_CODE = 'platformGoodsOuterId'
F_STATUS = 'goodsStatus'

# 「在售」判定（goodsStatus）
STATUS_ON_SALE = 'onSale'
STATUS_SOLD_OUT = 'soldOut'
# 只有在售算在架。
# ⚠️ `soldOut` 是「已下架」，**不是**「售罄但在架」（2026-11-07 用户确认）：
#   商家在后台手动下架商品后，接口返回的就是 soldOut。
#   早期版本把 soldOut 当在架，导致 124 个已下架商品被误判为"仍需下架"，
#   执行时才被 JS 以「已是下架状态」跳过 —— 计划表因此失真。
ON_SHELF_STATUSES = (STATUS_ON_SALE,)

# 兼容中文状态文案（旧 Excel 口径 / 手工数据 / 其他调用方可能传中文）
# 注意：「售罄」也视为不在架，与 soldOut 口径保持一致
ON_SHELF_LABELS = ('在售中', '在售', '出售中', '上架', '销售中')
OFF_SHELF_LABELS = ('已下架', '下架', '仓库中', '已删除', '删除', '已售罄', '售罄')

# 状态中文标签（与旧 Excel 口径保持一致，前端/日志无需改动）
STATUS_LABELS = {
    STATUS_ON_SALE: '在售中',
    STATUS_SOLD_OUT: '已售罄',
    'delete': '已删除',
}


@dataclass
class ShopGoods:
    """一条店铺商品。"""

    shop: str
    goods_id: str
    name: str
    status: str
    code: str = ''
    row_index: int = 0
    shop_id: str = ''
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_on_sale(self) -> bool:
        """是否在售（在架）。

        ⚠️ ``soldOut`` **不算**在架 —— 它是商家手动下架后的状态，不是"售罄但有货架"。
        同时兼容英文 ``goodsStatus``（接口口径）与中文状态文案（旧 Excel 口径）。
        """
        s = (self.status or '').strip()
        if not s:
            return False
        if s in ON_SHELF_STATUSES:
            return True
        # 先判否定再判肯定：「已下架」含「下架」子串，顺序反了会把在售误伤
        if any(k in s for k in OFF_SHELF_LABELS):
            return False
        return any(k in s for k in ON_SHELF_LABELS)

    def key(self) -> str:
        """全表唯一键：店铺 + 商品ID。"""
        return f'{self.shop}\x00{self.goods_id}'

    def to_dict(self) -> Dict[str, Any]:
        return {
            'shop': self.shop,
            'shop_id': self.shop_id,
            'goods_id': self.goods_id,
            'name': self.name,
            'status': self.status,
            'status_label': STATUS_LABELS.get(self.status, self.status),
            'code': self.code,
            'row_index': self.row_index,
            'is_on_sale': self.is_on_sale,
        }


@dataclass
class GoodsSnapshot:
    """一次实时拉取的完整快照。"""

    items: List[ShopGoods] = field(default_factory=list)
    source: str = 'erp_api'
    loaded_at: Optional[datetime] = None

    def __len__(self) -> int:
        return len(self.items)

    @property
    def shops(self) -> List[str]:
        seen: Dict[str, None] = {}
        for it in self.items:
            seen.setdefault(it.shop, None)
        return list(seen)

    def shop_counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for it in self.items:
            out[it.shop] = out.get(it.shop, 0) + 1
        return dict(sorted(out.items(), key=lambda x: -x[1]))

    def on_sale_items(self) -> List[ShopGoods]:
        return [it for it in self.items if it.is_on_sale]


def _text(v: Any) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v).strip()


# ── 页面内调用的 JS ────────────────────────────────────────
# 为什么在页面里 fetch：接口需要登录态的 cookie + 平台自动生成的请求头，
# 在页面上下文里调用才能带上，外部进程直连会被判定未授权。
FETCH_ALL_JS = r"""
async (args) => {
  const { apiPath, mallIds, pageSize } = args;
  const out = { items: [], errors: [], pages: 0 };
  let page = 1;
  const seen = new Set();
  while (page <= 60) {
    const payload = {
      mallIdList: mallIds && mallIds.length ? mallIds : null,
      status: 'offSale',        // 入参不生效，仅兼容旧签名
      page,
      pageSize: pageSize || 500,
      hasOuterId: null,
    };
    let d = null;
    try {
      const r = await fetch(apiPath, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        credentials: 'include',
      });
      const t = await r.text();
      d = JSON.parse(t);
    } catch (e) {
      out.errors.push('page' + page + ': ' + String(e).slice(0, 80));
      break;
    }
    if (!d || d.errorCode !== 20000) {
      out.errors.push('page' + page + ': ' + String((d && d.errorMsg) || 'bad response').slice(0, 120));
      break;
    }
    const res = d.result || {};
    const list = res.list || [];
    for (const g of list) {
      const id = String(g.platformGoodsId || '');
      if (id && !seen.has(id + '|' + (g.mallId || ''))) {
        seen.add(id + '|' + (g.mallId || ''));
        out.items.push(g);
      }
    }
    out.pages = page;
    const total = Number(res.total || 0);
    if (!list.length || (total && out.items.length >= total)) break;
    page += 1;
    await new Promise(r => setTimeout(r, 400));   // 节流，避免「操作太过频繁」
  }
  return out;
}
"""

LIST_SHOPS_JS = r"""
async () => {
  try {
    const r = await fetch('/escort/mall/list', { credentials: 'include' });
    const d = await r.json();
    const lst = (d.result && d.result.mallDTOList) || [];
    return { ok: true, shops: lst.map(m => ({ mallId: m.mallId, mallName: m.mallName })) };
  } catch (e) {
    return { ok: false, error: String(e).slice(0, 120) };
  }
}
"""

ERP_PAGE_URL = 'https://mms.pinduoduo.com/erp/goods/platform-goods'
ERP_GOODS_API = '/escort/origin_sku/mall_goods_list'


def list_shops(page) -> List[Dict[str, Any]]:
    """取当前账号下所有店铺（mallId / mallName）。"""
    try:
        r = page.evaluate(LIST_SHOPS_JS)
    except Exception as e:  # noqa: BLE001
        logger.warning('获取店铺列表失败: %s', e)
        return []
    if not r.get('ok'):
        logger.warning('获取店铺列表失败: %s', r.get('error'))
        return []
    shops = r.get('shops') or []
    logger.info('账号下店铺 %d 个: %s', len(shops), [s.get('mallName') for s in shops])
    return shops


def fetch_snapshot(
    page,
    *,
    mall_ids: Optional[List[int]] = None,
    page_size: int = 500,
) -> GoodsSnapshot:
    """通过 ERP 接口实时拉取店铺商品快照。

    Args:
        page: 已登录的 Playwright Page（需在 mms.pinduoduo.com 域下）
        mall_ids: 限定店铺 ID；None/空 表示全部店铺
        page_size: 每页条数（实测上限 500）

    Returns:
        GoodsSnapshot。拉取失败时 items 为空，errors 记录原因。
    """
    if page is None:
        raise RuntimeError('fetch_snapshot 需要已登录的 Page')

    # 确保在 ERP 域下（接口需要同源 cookie）
    try:
        cur = page.url or ''
    except Exception:
        cur = ''
    if 'mms.pinduoduo.com' not in cur:
        page.goto(ERP_PAGE_URL, wait_until='domcontentloaded', timeout=120_000)
        page.wait_for_timeout(6000)

    result = page.evaluate(FETCH_ALL_JS, {
        'apiPath': ERP_GOODS_API,
        'mallIds': mall_ids or [],
        'pageSize': page_size,
    })

    items: List[ShopGoods] = []
    for i, g in enumerate(result.get('items') or []):
        goods_id = _text(g.get(F_GOODS_ID))
        name = _text(g.get(F_NAME))
        shop = _text(g.get(F_SHOP_NAME))
        if not goods_id or not name or not shop:
            continue
        items.append(ShopGoods(
            shop=shop,
            shop_id=_text(g.get(F_SHOP_ID)),
            goods_id=goods_id,
            name=name,
            status=_text(g.get(F_STATUS)),
            code=_text(g.get(F_CODE)),
            row_index=i + 1,
        ))

    # 同一「店铺 + 商品ID」只留一条
    dedup: Dict[str, ShopGoods] = {}
    for it in items:
        dedup.setdefault(it.key(), it)
    items = list(dedup.values())

    snap = GoodsSnapshot(items=items, source='erp_api', loaded_at=datetime.now())
    on_sale = sum(1 for it in items if it.is_on_sale)
    logger.info(
        '店铺商品快照(接口): %d 条 / %d 个店铺（在架 %d，不在架 %d）pages=%s errors=%s',
        len(snap), len(snap.shops), on_sale, len(snap) - on_sale,
        result.get('pages'), result.get('errors') or '-',
    )
    if result.get('errors'):
        logger.warning('接口拉取存在错误: %s', result['errors'])
    return snap


def fetch_snapshot_via_pool(pool, *, mall_ids: Optional[List[int]] = None,
                            timeout: float = 180.0) -> GoodsSnapshot:
    """通过浏览器池执行 :func:`fetch_snapshot`（供 Flask 路由使用）。"""
    def _run(page):
        return fetch_snapshot(page, mall_ids=mall_ids)

    return pool.execute(_run, timeout=timeout)


__all__ = [
    'F_SHOP_ID', 'F_SHOP_NAME', 'F_GOODS_ID', 'F_NAME', 'F_CODE', 'F_STATUS',
    'ON_SHELF_STATUSES', 'STATUS_LABELS', 'STATUS_ON_SALE', 'STATUS_SOLD_OUT',
    'GoodsSnapshot', 'ShopGoods',
    'ERP_GOODS_API', 'ERP_PAGE_URL',
    'fetch_snapshot', 'fetch_snapshot_via_pool', 'list_shops',
]
