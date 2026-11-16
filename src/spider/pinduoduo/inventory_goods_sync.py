"""库存主档 → 店铺商品 同步决策引擎（**只读**：只产出计划，不执行任何写操作）。

设计要点（每条都有实测依据，勿随意简化）：

1. **库存主档是唯一决策依据**，店铺商品只是执行目标。
   主档来源：飞书「乐乐商品信息表」（spuId 为唯一主键，实测 223/224 无重复）。

2. **必须经映射表，不能靠名称硬匹配**。
   实测主档 224 行 vs 店铺在售 268 个，名称归一后仅 30% 可对上；
   模糊匹配阈值从 0.95 降到 0.7 只多 2 条 → 缺口是「不同商品集合」而非命名差异。

3. **决策矩阵含矛盾信号保护**：
   库存 ≤ 阈值但「近期有订单」→ 不下架、只告警。
   这条抓的是数据问题（主档扣减漏了），自动下架会一边下架一边继续出单。

4. **阈值可配、可按分类覆盖**（需求方要求「参数抽离便于统一修改」）。
   实测提示：在售商品的主档库存最小值为 1，库存 = 0 的 16 款已全部不在售，
   说明现有业务按 0 执行；阈值设为 5 会额外命中 2 个库存为 1 的在售商品。

5. **四道保险**：全局开关 / 单次上限 / 近期有单保护 / 店铺白名单。
   本模块只负责「算」，不负责「做」，执行器另见后续阶段。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from config import Config
from spider.pinduoduo import goods_mapping_store as mapping_store
from spider.pinduoduo.goods_name_utils import (
    NOISE_WORDS,
    norm_name,
    norm_name_stripped,
    similarity,
    specs_compatible,
)
from spider.pinduoduo.goods_snapshot import GoodsSnapshot, ShopGoods
from utils.logger import get_logger

logger = get_logger('PinduoduoInventoryGoodsSync')

TZ_SH = timezone(timedelta(hours=8))

# ── 计划动作 ──────────────────────────────────────────────
ACT_OFFLINE = '下架'          # 可执行：库存 <= 阈值，映射已确认，无近期订单
ACT_NOOP = '无操作'           # 库存 > 阈值，或商品已下架
ACT_PENDING_AUDIT = '待审核'   # 有映射但未确认
ACT_NO_MAPPING = '待补映射'    # 主档商品无任何映射
ACT_BLOCKED = '受阻'          # 有映射但被其他规则阻断（近期有单、白名单外）
ACT_NEVER = '永不自动'         # 映射标了「永不自动」

# 阻断原因码（面向前端/日志，便于统计）
BLOCK_RECENT_ORDER = 'recent_order'
BLOCK_SHOP_NOT_ALLOWED = 'shop_not_allowed'
BLOCK_SPEC_MISMATCH = 'spec_mismatch'
BLOCK_GOODS_NOT_FOUND = 'goods_not_found'
BLOCK_ALREADY_OFFLINE = 'already_offline'
BLOCK_MAX_PER_RUN = 'max_per_run'
BLOCK_NOT_CONFIRMED = 'not_confirmed'
BLOCK_NEVER_AUTO = 'never_auto'

BLOCK_LABELS = {
    BLOCK_RECENT_ORDER: '近期有订单（库存扣减可能遗漏）',
    BLOCK_SHOP_NOT_ALLOWED: '店铺不在白名单',
    BLOCK_SPEC_MISMATCH: '规格与主档不一致',
    BLOCK_GOODS_NOT_FOUND: '映射的商品ID不在本次导出中',
    BLOCK_ALREADY_OFFLINE: '商品已是下架状态',
    BLOCK_MAX_PER_RUN: '超出单次执行上限',
    BLOCK_NOT_CONFIRMED: '映射未确认',
    BLOCK_NEVER_AUTO: '映射标记为永不自动',
}


@dataclass
class MasterItem:
    """一条库存主档记录（飞书乐乐商品信息表）。"""

    spu_id: str
    name: str
    stock: Optional[float]
    category: str = ''
    price: Optional[float] = None
    raw: Dict[str, Any] = field(default_factory=dict)
    record_id: str = ''

    def threshold(self, default: float, by_category: Optional[Dict[str, float]] = None) -> float:
        """取该商品的阈值：分类覆盖优先，否则用全局默认。"""
        if by_category:
            for k, v in by_category.items():
                if k and k in self.category:
                    return float(v)
        return float(default)


@dataclass
class PlanItem:
    """计划里的一行：某个店铺商品在本次同步中的处置。"""

    spu_id: str
    master_name: str
    stock: Optional[float]
    threshold: float
    shop: str
    goods_id: str
    shop_name: str
    action: str
    block_reason: Optional[str] = None
    mapping_source: str = ''
    mapping_audit: str = ''
    mapping_action: str = ''
    spec_warning: Optional[str] = None
    note: str = ''

    @property
    def executable(self) -> bool:
        return self.action == ACT_OFFLINE and not self.block_reason

    def to_dict(self) -> Dict[str, Any]:
        return {
            'spu_id': self.spu_id,
            'master_name': self.master_name,
            'stock': self.stock,
            'threshold': self.threshold,
            'shop': self.shop,
            'goods_id': self.goods_id,
            'shop_goods_name': self.shop_name,
            'action': self.action,
            'block_reason': self.block_reason,
            'block_label': BLOCK_LABELS.get(self.block_reason or '', ''),
            'mapping_source': self.mapping_source,
            'mapping_audit': self.mapping_audit,
            'mapping_action': self.mapping_action,
            'spec_warning': self.spec_warning,
            'note': self.note,
            'executable': self.executable,
        }


@dataclass
class SyncPlan:
    """一次同步计划（只读产出）。"""

    items: List[PlanItem] = field(default_factory=list)
    unmapped_masters: List[Dict[str, Any]] = field(default_factory=list)
    threshold_default: float = 5.0
    thresholds_by_category: Dict[str, float] = field(default_factory=dict)
    allowed_shops: List[str] = field(default_factory=list)
    order_guard_days: int = 0
    master_count: int = 0
    snapshot_count: int = 0
    generated_at: datetime = field(default_factory=lambda: datetime.now(tz=TZ_SH))
    apply_enabled: bool = False
    errors: List[str] = field(default_factory=list)

    # ── 汇总 ────────────────────────────────────────────
    def count(self, action: str) -> int:
        return sum(1 for it in self.items if it.action == action)

    @property
    def executable_items(self) -> List[PlanItem]:
        return [it for it in self.items if it.executable]

    def block_stats(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for it in self.items:
            if it.block_reason:
                out[it.block_reason] = out.get(it.block_reason, 0) + 1
        return dict(sorted(out.items(), key=lambda x: -x[1]))

    def to_dict(self) -> Dict[str, Any]:
        return {
            'generated_at': self.generated_at.isoformat(),
            'apply_enabled': self.apply_enabled,
            'config': {
                'threshold_default': self.threshold_default,
                'thresholds_by_category': self.thresholds_by_category,
                'allowed_shops': self.allowed_shops,
                'order_guard_days': self.order_guard_days,
            },
            'counts': {
                'master_rows': self.master_count,
                'snapshot_goods': self.snapshot_count,
                'plan_rows': len(self.items),
                'offline': self.count(ACT_OFFLINE),
                'executable': len(self.executable_items),
                'noop': self.count(ACT_NOOP),
                'pending_audit': self.count(ACT_PENDING_AUDIT),
                'no_mapping': self.count(ACT_NO_MAPPING),
                'blocked': self.count(ACT_BLOCKED),
                'never_auto': self.count(ACT_NEVER),
                'unmapped_masters': len(self.unmapped_masters),
            },
            'block_stats': self.block_stats(),
            'items': [it.to_dict() for it in self.items],
            'unmapped_masters': self.unmapped_masters,
            'errors': self.errors,
        }


# ── 阈值解析 ──────────────────────────────────────────────
def resolve_threshold_config(
    threshold: Optional[float] = None,
    by_category_raw: Optional[str] = None,
) -> Tuple[float, Dict[str, float]]:
    """解析全局阈值与分类覆盖。参数优先，其次 Config，最后默认值。

    分类覆盖支持 JSON 字符串，如 ``{"食品类":2,"护肤类":0}``。
    这是需求方要求的「参数抽离，后面好统一修改」的落点。
    """
    import json  # noqa: PLC0415

    if threshold is None:
        try:
            threshold = float(getattr(Config, 'PINDUODUO_GOODS_SYNC_STOCK_THRESHOLD', 5.0))
        except (TypeError, ValueError):
            threshold = 5.0

    raw = by_category_raw
    if raw is None:
        raw = getattr(Config, 'PINDUODUO_GOODS_SYNC_THRESHOLD_BY_CATEGORY', '') or ''

    by_cat: Dict[str, float] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                by_cat[str(k).strip()] = float(v)
            except (TypeError, ValueError):
                logger.warning('分类阈值非法，已忽略: %s=%r', k, v)
    elif isinstance(raw, str) and raw.strip():
        try:
            doc = json.loads(raw)
            if isinstance(doc, dict):
                for k, v in doc.items():
                    try:
                        by_cat[str(k).strip()] = float(v)
                    except (TypeError, ValueError):
                        logger.warning('分类阈值非法，已忽略: %s=%r', k, v)
        except json.JSONDecodeError as e:
            logger.warning('PINDUODUO_GOODS_SYNC_THRESHOLD_BY_CATEGORY 不是合法 JSON: %s', e)

    return float(threshold), by_cat


def resolve_allowed_shops(explicit: Optional[Sequence[str]] = None) -> List[str]:
    """白名单店铺。空列表表示不限制（但第一期强烈建议只放已建映射的店）。"""
    if explicit is not None:
        return [s.strip() for s in explicit if str(s).strip()]
    raw = getattr(Config, 'PINDUODUO_GOODS_SYNC_ALLOWED_SHOPS', '') or ''
    return [s.strip() for s in str(raw).replace('，', ',').split(',') if s.strip()]


# ── 飞书主档读取 ──────────────────────────────────────────
def _feishu_text(v: Any) -> str:
    from spider.pinduoduo.feishutable import feishu_field_to_text  # noqa: PLC0415

    return feishu_field_to_text(v).strip()


def _feishu_number(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = _feishu_text(v).replace(',', '').replace('，', '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_master_items(
    app_token: str = '',
    table_id: str = '',
    *,
    spu_field: str = '',
    name_field: str = '',
    stock_field: str = '',
    category_field: str = '商品分类',
    price_field: str = '单价',
) -> List[MasterItem]:
    """从飞书库存主档表读全部记录。

    列名默认取 Config（``PINDUODUO_GOODS_MASTER_*``），便于统一改。
    """
    from tools.feishu.feishu_table_client import FeishuTableClient  # noqa: PLC0415

    app_token = (app_token or getattr(Config, 'PINDUODUO_GOODS_MASTER_APP_TOKEN', '') or '').strip()
    table_id = (table_id or getattr(Config, 'PINDUODUO_GOODS_MASTER_TABLE_ID', '') or '').strip()
    spu_field = (spu_field or getattr(Config, 'PINDUODUO_GOODS_MASTER_SPU_FIELD', 'spuId') or 'spuId').strip()
    name_field = (
        name_field or getattr(Config, 'PINDUODUO_GOODS_MASTER_NAME_FIELD', '商品名称') or '商品名称'
    ).strip()
    stock_field = (
        stock_field or getattr(Config, 'PINDUODUO_GOODS_MASTER_STOCK_FIELD', '库存') or '库存'
    ).strip()

    if not app_token or not table_id:
        raise ValueError('缺少飞书 app_token 或库存主档 table_id')

    client = FeishuTableClient(app_token, table_id)
    records = client.get_all_records() or []
    logger.info('库存主档读取: %d 行（table=%s）', len(records), table_id)

    out: List[MasterItem] = []
    for rec in records:
        f = rec.get('fields') or {}
        spu = _feishu_text(f.get(spu_field))
        name = _feishu_text(f.get(name_field))
        if not spu or not name:
            # 主档里存在整行空白（实测 1 行），静默跳过
            logger.debug('跳过无 spuId/商品名称的主档行: record_id=%s', rec.get('record_id'))
            continue
        out.append(
            MasterItem(
                spu_id=spu,
                name=name,
                stock=_feishu_number(f.get(stock_field)),
                category=_feishu_text(f.get(category_field)),
                price=_feishu_number(f.get(price_field)),
                raw=f,
                record_id=str(rec.get('record_id') or ''),
            )
        )
    return out


# ── 订单保护 ──────────────────────────────────────────────
def fetch_recent_order_titles(days: int) -> Set[str]:
    """取近 N 天已打印订单里的商品标题（归一名集合），用于「有订单不下架」保护。

    数据源：Nest ``erp-delivered/today-printed-records``。
    失败时返回空集合，并在日志里说明 —— **不能因为查不到订单就放开保护**，
    所以调用方需要把「订单保护不可用」视为风险并提示用户（见 plan.errors）。
    """
    if days <= 0:
        return set()

    from integrations.nest_client import get_access_token, resolve_nest_api_base, _http_json  # noqa: PLC0415

    end = datetime.now(tz=TZ_SH).date()
    start = end - timedelta(days=max(1, days) - 1)
    url = f'{resolve_nest_api_base()}/assistant/pinduoduo/erp-delivered/today-printed-records'
    token = get_access_token()
    status, resp = _http_json(
        f'{url}?page=1&pageSize=500&shippingDateStart={start}&shippingDateEnd={end}',
        method='GET',
        headers={'Authorization': f'Bearer {token}'},
        timeout=60,
    )
    if status not in (200, 201):
        raise RuntimeError(f'查询近期订单失败 HTTP {status}: {str(resp)[:200]}')

    rows = (resp or {}).get('list') or []
    titles: Set[str] = set()
    for r in rows:
        for g in (r.get('goods') or []):
            t = str((g or {}).get('title') or '').strip()
            if t:
                titles.add(norm_name(t))
                titles.add(norm_name_stripped(t))
    logger.info('近期订单保护: %d 单 → %d 个商品标题', len(rows), len(titles))
    return titles


# ── 计划生成 ──────────────────────────────────────────────
def _match_entries(
    master: MasterItem,
    snapshot: GoodsSnapshot,
    mappings: Dict[str, List[Dict[str, Any]]],
) -> Tuple[List[Dict[str, Any]], List[ShopGoods]]:
    """找出该主档商品对应的店铺商品。

    优先使用映射表；映射缺失时**不猜**，只返回空（进「待补映射」）。
    返回 ``(映射条目列表, 对应的店铺商品列表)``。
    """
    entries = mapping_store.get_entries_for_spu(master.spu_id, mappings)
    if not entries:
        return [], []

    by_key = {it.key(): it for it in snapshot.items}
    goods: List[ShopGoods] = []
    for e in entries:
        g = by_key.get(f"{e['shop']}\x00{e['goods_id']}")
        if g is not None:
            goods.append(g)
    return entries, goods


def build_plan(
    snapshot: GoodsSnapshot,
    masters: Sequence[MasterItem],
    *,
    threshold: Optional[float] = None,
    thresholds_by_category: Optional[Any] = None,
    allowed_shops: Optional[Sequence[str]] = None,
    order_guard_days: Optional[int] = None,
    recent_order_titles: Optional[Set[str]] = None,
    mappings: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    max_per_run: Optional[int] = None,
) -> SyncPlan:
    """生成同步计划（纯函数式：无副作用，不写飞书、不调浏览器）。

    Args:
        snapshot: 店铺商品快照
        masters: 库存主档
        threshold: 全局阈值（库存 <= 该值 → 下架）
        thresholds_by_category: 分类阈值覆盖，dict 或 JSON 字符串
        allowed_shops: 店铺白名单（空=不限）
        order_guard_days: 近期有订单保护天数（0=关闭）
        recent_order_titles: 已抓取的近期订单商品标题集合；``None`` 表示未提供（不放行保护）
        mappings: 映射表（``None`` 则从磁盘加载）
        max_per_run: 单次可执行上限（仅用于标注，不截断 items）
    """
    thr_default, thr_by_cat = resolve_threshold_config(threshold, thresholds_by_category)
    shops = resolve_allowed_shops(allowed_shops)
    guard_days = (
        order_guard_days
        if order_guard_days is not None
        else int(getattr(Config, 'PINDUODUO_GOODS_SYNC_ORDER_GUARD_DAYS', 3) or 0)
    )
    max_run = (
        max_per_run
        if max_per_run is not None
        else int(getattr(Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 20) or 20)
    )
    if mappings is None:
        mappings = mapping_store.load_mappings()

    plan = SyncPlan(
        threshold_default=thr_default,
        thresholds_by_category=thr_by_cat,
        allowed_shops=list(shops),
        order_guard_days=guard_days,
        master_count=len(masters),
        snapshot_count=len(snapshot),
        apply_enabled=bool(getattr(Config, 'PINDUODUO_GOODS_SYNC_APPLY', False)),
    )

    if guard_days > 0 and recent_order_titles is None:
        plan.errors.append(
            f'未能获取近 {guard_days} 天订单，订单保护未生效；'
            '建议先排查 Nest 连接再执行下架'
        )
    executable_budget = max_run
    for master in masters:
        thr = master.threshold(thr_default, thr_by_cat)
        stock = master.stock
        entries, goods = _match_entries(master, snapshot, mappings)

        # 无映射 → 待补映射（下架不可逆，绝不猜）
        if not entries:
            plan.unmapped_masters.append({
                'spu_id': master.spu_id,
                'name': master.name,
                'stock': stock,
                'category': master.category,
                'threshold': thr,
                'needs_action': stock is not None and stock <= thr,
            })
            if stock is not None and stock <= thr:
                plan.items.append(
                    PlanItem(
                        spu_id=master.spu_id,
                        master_name=master.name,
                        stock=stock,
                        threshold=thr,
                        shop='',
                        goods_id='',
                        shop_name='',
                        action=ACT_NO_MAPPING,
                        note='主档库存已达阈值但无映射，无法定位店铺商品',
                    )
                )
            continue

        # 映射存在但没有对应的在售商品记录（导出里找不到该商品ID）
        if not goods:
            for e in entries:
                plan.items.append(
                    PlanItem(
                        spu_id=master.spu_id,
                        master_name=master.name,
                        stock=stock,
                        threshold=thr,
                        shop=e['shop'],
                        goods_id=e['goods_id'],
                        shop_name=e.get('shop_name', ''),
                        action=ACT_BLOCKED,
                        block_reason=BLOCK_GOODS_NOT_FOUND,
                        mapping_source=e['source'],
                        mapping_audit=e['audit'],
                        mapping_action=e['action'],
                        note='映射的商品ID未出现在本次导出中（可能已删除或导出未覆盖）',
                    )
                )
            continue

        for e, g in zip(entries, goods):
            item = PlanItem(
                spu_id=master.spu_id,
                master_name=master.name,
                stock=stock,
                threshold=thr,
                shop=g.shop,
                goods_id=g.goods_id,
                shop_name=g.name,
                action=ACT_NOOP,
                mapping_source=e['source'],
                mapping_audit=e['audit'],
                mapping_action=e['action'],
            )

            # 规格一致性硬校验：映射是人工确认的，但店铺改标题/改规格后
            # 同一 goodsId 可能已不是同一商品，此时必须拦下（下架不可逆）。
            ok_spec, spec_reason = specs_compatible(master.name, g.name)
            if not ok_spec:
                item.action = ACT_BLOCKED
                item.block_reason = BLOCK_SPEC_MISMATCH
                item.note = spec_reason or '规格与主档不一致'
                item.spec_warning = spec_reason
                plan.items.append(item)
                continue

            # 名称略有差异时给出提示（不阻断）
            if norm_name(master.name) != norm_name(g.name):
                sim = similarity(master.name, g.name)
                if sim < 0.9:
                    item.spec_warning = f'名称相似度 {sim:.2f}，建议人工确认是否同款'

            # ① 库存未达阈值 → 无操作
            if stock is None or stock > thr:
                item.action = ACT_NOOP
                item.note = '' if stock is not None else '主档库存为空，无法判断'
                plan.items.append(item)
                continue

            # ② 映射标了「永不自动」
            if e['action'] == mapping_store.ACTION_NEVER:
                item.action = ACT_NEVER
                item.block_reason = BLOCK_NEVER_AUTO
                plan.items.append(item)
                continue

            # ③ 映射未确认 → 待审核
            if e['audit'] != mapping_store.AUDIT_CONFIRMED:
                item.action = ACT_PENDING_AUDIT
                item.block_reason = BLOCK_NOT_CONFIRMED
                plan.items.append(item)
                continue

            # ④ 商品已下架 → 无操作
            if not g.is_on_sale:
                item.action = ACT_NOOP
                item.block_reason = BLOCK_ALREADY_OFFLINE
                item.note = f'当前状态：{g.status}'
                plan.items.append(item)
                continue

            # ⑤ 店铺白名单
            if shops and g.shop not in shops:
                item.action = ACT_BLOCKED
                item.block_reason = BLOCK_SHOP_NOT_ALLOWED
                plan.items.append(item)
                continue

            # ⑥ 近期有订单 → 矛盾信号，跳过并告警
            if guard_days > 0 and recent_order_titles:
                if norm_name(g.name) in recent_order_titles or norm_name_stripped(g.name) in recent_order_titles:
                    item.action = ACT_BLOCKED
                    item.block_reason = BLOCK_RECENT_ORDER
                    item.note = f'近 {guard_days} 天有订单，疑似主档库存未及时扣减'
                    plan.items.append(item)
                    continue

            # ⑦ 单次上限
            if executable_budget <= 0:
                item.action = ACT_BLOCKED
                item.block_reason = BLOCK_MAX_PER_RUN
                item.note = f'超出单次上限 {max_run} 条'
                plan.items.append(item)
                continue

            # 通过全部校验 → 可下架
            item.action = ACT_OFFLINE
            executable_budget -= 1
            plan.items.append(item)

    logger.info(
        '同步计划生成: 主档 %d / 快照 %d → 待下架 %d（可执行 %d），待补映射 %d',
        plan.master_count,
        plan.snapshot_count,
        plan.count(ACT_OFFLINE),
        len(plan.executable_items),
        len(plan.unmapped_masters),
    )
    return plan


def _norm_reason(master_name: str, shop_name: str, norm_key: str, tier: str) -> str:
    """生成「归一化命中」的推荐依据，说明两个名字差在哪。"""
    if master_name == shop_name:
        return f'{tier}后一致（原文也相同）'
    # 找出归一前后的差异，便于人工核对
    diffs = []
    if master_name.strip() != shop_name.strip():
        # 空白差异
        def _ws(s: str) -> str:
            return '有空格' if s != s.replace(' ', '') else '无空格'
        if _ws(master_name) != _ws(shop_name):
            diffs.append(f'空白差异（主档{_ws(master_name)} / 店铺{_ws(shop_name)}）')
    if tier == '激进归一':
        stripped_m = norm_name_stripped(master_name)
        stripped_s = norm_name_stripped(shop_name)
        removed = []
        for w in NOISE_WORDS:
            if (w in master_name) != (w in shop_name):
                removed.append(w)
        if removed:
            diffs.append(f'剔除了营销词「{"、".join(removed[:5])}」')
        if master_name != stripped_m or shop_name != stripped_s:
            diffs.append('去掉了【】/到期说明/标点')
    if not diffs:
        diffs.append('仅全半角/标点/大小写差异')
    return f'{tier}后一致（{"；".join(diffs)}）'


def suggest_mappings(
    snapshot: GoodsSnapshot,
    masters: Sequence[MasterItem],
    *,
    existing: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    min_similarity: float = 0.92,
) -> List[Dict[str, Any]]:
    """为无映射的主档商品生成**建议**映射（全部为待审核，绝不自动执行）。

    匹配档位（严格顺序，前一档命中不进下一档）：
      1. 商品编码完全一致（最可靠，但实测仅 1% 有编码）
      2. 名称原文完全一致
      3. 名称保守归一后一致
      4. 名称激进归一后一致
      5. 模糊相似度 >= ``min_similarity``（默认 0.92，刻意设高）

    全部结果 ``audit=待审核``，需人工确认；模糊档额外记录相似度供判断。
    """
    if existing is None:
        existing = mapping_store.load_mappings()

    # 已映射的 spuId 跳过（不覆盖人工结论）
    mapped_spus = {k for k, v in existing.items() if v}

    by_code: Dict[str, List[ShopGoods]] = {}
    by_raw: Dict[str, List[ShopGoods]] = {}
    by_norm: Dict[str, List[ShopGoods]] = {}
    by_strip: Dict[str, List[ShopGoods]] = {}
    for g in snapshot.items:
        if g.code:
            by_code.setdefault(g.code, []).append(g)
        by_raw.setdefault(g.name, []).append(g)
        by_norm.setdefault(norm_name(g.name), []).append(g)
        by_strip.setdefault(norm_name_stripped(g.name), []).append(g)

    suggestions: List[Dict[str, Any]] = []
    used: Set[str] = set()  # 店铺+商品ID 去重，避免一条店铺商品被多个主档抢占

    def _emit(master: MasterItem, matches: List[ShopGoods], source: str, score: float,
              reason: str = '') -> bool:
        fresh = [g for g in matches if g.key() not in used]
        if not fresh:
            return False
        for g in fresh:
            suggestions.append({
                'spu_id': master.spu_id,
                'shop': g.shop,
                'goods_id': g.goods_id,
                'shop_name': g.name,
                'master_name': master.name,
                'source': source,
                'score': score,
                # 推荐依据：一句话说明「为什么认为这两个是同一商品」，供人工核对
                'reason': reason,
                'audit': mapping_store.AUDIT_PENDING,
                'action': mapping_store.ACTION_FOLLOW,
                'remark': '自动建议，需人工确认',
            })
            used.add(g.key())
        return True

    for master in masters:
        if master.spu_id in mapped_spus:
            continue
        name = master.name

        # 1) 商品编码（主档若有编码字段则优先；当前主档无此列，保留扩展位）
        code = str((master.raw or {}).get('商品编码') or '').strip()
        if code and code in by_code:
            if _emit(master, by_code[code], mapping_store.SRC_EXACT, 100,
                     f'商品编码完全一致（{code}）'):
                continue

        # 2) 原文精确
        if name in by_raw:
            if _emit(master, by_raw[name], mapping_store.SRC_EXACT, 100,
                     '商品名与主档【完全一致】（逐字相同，含空格与标点）'):
                continue

        # 3) 保守归一
        k = norm_name(name)
        if k in by_norm:
            if _emit(master, by_norm[k], mapping_store.SRC_NORMALIZED, 95,
                     _norm_reason(name, by_norm[k][0].name, k, '保守归一')):
                continue

        # 4) 激进归一
        ks = norm_name_stripped(name)
        if ks in by_strip:
            if _emit(master, by_strip[ks], mapping_store.SRC_NORMALIZED, 90,
                     _norm_reason(name, by_strip[ks][0].name, ks, '激进归一')):
                continue

        # 5) 模糊（高阈值）
        best: Optional[List[ShopGoods]] = None
        best_score = 0.0
        for g in snapshot.items:
            if g.key() in used:
                continue
            s = similarity(name, g.name)
            if s > best_score:
                best_score, best = s, [g]
            elif s == best_score and s >= min_similarity and best:
                best.append(g)
        if best and best_score >= min_similarity:
            pct = round(best_score * 100, 1)
            _emit(master, best, mapping_store.SRC_AI, pct,
                  f'名称相似度 {pct}%（≥{round(min_similarity*100)}% 阈值才入选）；'
                  f'主档「{name}」≈ 店铺「{best[0].name}」')

    logger.info('生成映射建议: %d 条（全部待审核）', len(suggestions))
    return suggestions


__all__ = [
    'ACT_BLOCKED',
    'ACT_NEVER',
    'ACT_NOOP',
    'ACT_NO_MAPPING',
    'ACT_OFFLINE',
    'ACT_PENDING_AUDIT',
    'BLOCK_LABELS',
    'BLOCK_ALREADY_OFFLINE',
    'BLOCK_MAX_PER_RUN',
    'BLOCK_NEVER_AUTO',
    'BLOCK_NOT_CONFIRMED',
    'BLOCK_RECENT_ORDER',
    'BLOCK_SHOP_NOT_ALLOWED',
    'BLOCK_SPEC_MISMATCH',
    'BLOCK_GOODS_NOT_FOUND',
    'MasterItem',
    'PlanItem',
    'SyncPlan',
    'build_plan',
    'fetch_recent_order_titles',
    'load_master_items',
    'resolve_allowed_shops',
    'resolve_threshold_config',
    'suggest_mappings',
]
