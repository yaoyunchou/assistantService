"""店铺商品快照：读取拼多多商家后台「商品管理 → 导出」的 xlsx。

数据来源说明：
- 导出文件列固定为 ``店铺名称 / 商品ID / 商品名称 / 商品编码 / 销售状态``。
- ``商品ID`` 全表唯一，是店铺侧的**真正主键**（下架执行的目标）。
- ``商品编码`` 实测填充率仅 1%，不能作为对齐主键，仅在对上时用作最强证据。
- 同一款货会铺到多个店铺，跨店同名很常见（实测 38 组），因此**店铺名必须参与键**。

设计取舍：
- 不做实时接口抓取，因为导出批量、稳定、免频繁请求；
  实时校验留给真正执行下架的时刻（见 ``inventory_goods_sync`` 的 precheck）。
- 导出目录约定 ``docs/拼多多商品数据/``，按文件名中的 12–13 位店铺 ID 命名，
  取修改时间最新的一个文件；也可用配置显式指定。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.logger import get_logger

logger = get_logger('PinduoduoGoodsSnapshot')

# 导出表头（顺序与拼多多后台一致，但读取按名称定位，允许列顺序变化）
COL_SHOP = '店铺名称'
COL_GOODS_ID = '商品ID'
COL_NAME = '商品名称'
COL_CODE = '商品编码'
COL_STATUS = '销售状态'
# 其他常见状态列名（多 sheet 分店格式里叫「状态」）
COL_STATUS_ALIASES = ('销售状态', '状态', '商品状态', '上架状态')

REQUIRED_COLS = (COL_SHOP, COL_GOODS_ID, COL_NAME)

# 「在售」判定：导出里的销售状态文案
ON_SALE_KEYWORDS = ('在售', '出售中', '上架')
OFF_SALE_KEYWORDS = ('已下架', '下架', '仓库中')
# 「售罄」在架但无库存，语义上仍属在售（不应被当作已下架而跳过下架动作）
SOLD_OUT_KEYWORDS = ('售罄',)


@dataclass
class ShopGoods:
    """一条店铺商品（一行导出记录）。"""

    shop: str
    goods_id: str
    name: str
    status: str
    code: str = ''
    row_index: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_on_sale(self) -> bool:
        """是否在架。

        「已下架」含「下架」子串，故必须**先判否定**再判肯定，否则会被「在售」
        误伤。另外「售罄」虽然没货，商品仍在架上，因此视为在售
        （否则会跳过下架动作，货架继续展示无货商品）。
        """
        s = (self.status or '').strip()
        if not s:
            return False
        if any(k in s for k in SOLD_OUT_KEYWORDS):
            return True
        if any(k in s for k in OFF_SALE_KEYWORDS):
            return False
        return any(k in s for k in ON_SALE_KEYWORDS)

    def key(self) -> str:
        """全表唯一键：店铺 + 商品ID。"""
        return f'{self.shop}\x00{self.goods_id}'

    def to_dict(self) -> Dict[str, Any]:
        return {
            'shop': self.shop,
            'goods_id': self.goods_id,
            'name': self.name,
            'status': self.status,
            'code': self.code,
            'row_index': self.row_index,
            'is_on_sale': self.is_on_sale,
        }


@dataclass
class GoodsSnapshot:
    """一次导出的完整快照。"""

    items: List[ShopGoods] = field(default_factory=list)
    source_path: Optional[Path] = None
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


def _cell_text(v: Any) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and v == int(v):
        # Excel 里 12 位数字常被读成 float，直接 str 会得到 1.0105e+12
        return str(int(v))
    return str(v).strip()


def resolve_export_path(
    explicit: str = '',
    search_dir: str = 'docs/拼多多商品数据',
) -> Optional[Path]:
    """定位店铺商品导出 xlsx。

    优先级：``explicit`` 全路径 > ``search_dir`` 下最新修改的 ``*.xlsx``。
    ``explicit`` 为相对路径时按项目根解析。
    """
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            from utils.path_helper import get_project_root  # noqa: PLC0415

            p = get_project_root() / p
        if p.is_file():
            return p
        logger.warning('指定的店铺商品导出文件不存在: %s', p)

    d = Path(search_dir)
    if not d.is_absolute():
        from utils.path_helper import get_project_root  # noqa: PLC0415

        d = get_project_root() / d
    if not d.is_dir():
        logger.warning('店铺商品导出目录不存在: %s', d)
        return None

    cands = [p for p in d.glob('*.xlsx') if not p.name.startswith('~$')]
    if not cands:
        logger.warning('店铺商品导出目录下无 xlsx: %s', d)
        return None

    # 只接受「商品级」表：必须含 商品ID/商品名称 列。
    # 目录里可能同时存在「汇总统计表」（如 各店铺商品清单.xlsx 的「汇总」sheet），
    # 单纯按修改时间取最新会误选到它 —— 实测踩过这个坑。
    usable: list[tuple[float, Path]] = []
    for p in cands:
        try:
            peek_columns(p)
        except Exception as e:
            logger.info('跳过非商品级导出 %s：%s', p.name, e)
            continue
        usable.append((p.stat().st_mtime, p))

    if not usable:
        logger.warning('目录下没有可用的商品级导出（需含 商品ID/商品名称 列）: %s', d)
        return None

    latest = max(usable, key=lambda x: x[0])[1]
    logger.info('使用最新的店铺商品导出: %s', latest)
    return latest


def peek_columns(path: Path) -> list[str]:
    """读取文件里所有「看起来像商品表」的 sheet 的列名，用于快速判断是否可用。

    兼容两种格式：
      - 单表：一行表头含 店铺名称/商品ID/商品名称
      - 多 sheet 分店：每个分店 sheet 表头含 商品ID/商品名称（店铺名取 sheet 名）

    ⚠️ 这里**不能用** ``read_only=True``：若 xlsx 缺少 ``<dimension>`` 记录，
    openpyxl 只读模式会把 sheet 误报成 1 行 1 列（实测 ``店铺商品导出*.xlsx`` 就是这种），
    导致明明有数据却被判为「空表」。普通模式虽慢一点但结果可靠。
    """
    import openpyxl  # noqa: PLC0415

    wb = openpyxl.load_workbook(str(path), data_only=True)
    try:
        found: list[str] = []
        for ws in wb.worksheets:
            header = next(ws.iter_rows(values_only=True), None)
            if not header:
                continue
            cols = {_cell_text(h) for h in header if _cell_text(h)}
            if COL_GOODS_ID in cols and COL_NAME in cols:
                found.extend(sorted(cols))
        if not found:
            raise ValueError('无商品级 sheet（需含 商品ID/商品名称 列）')
        return found
    finally:
        wb.close()


def _read_sheet_rows(ws, shop_override: str = '') -> List[ShopGoods]:
    """从一个 sheet 读商品行。

    ``shop_override`` 非空时（多 sheet 分店格式），店铺名取 sheet 名，
    因为这种格式的 sheet 内没有「店铺名称」列。
    """
    rows = ws.iter_rows(values_only=True)
    try:
        header = next(rows)
    except StopIteration:
        return []

    idx: Dict[str, int] = {}
    for i, h in enumerate(header):
        name = _cell_text(h)
        if name:
            idx.setdefault(name, i)

    required = [COL_GOODS_ID, COL_NAME] if shop_override else list(REQUIRED_COLS)
    missing = [c for c in required if c not in idx]
    if missing:
        raise ValueError(f'表缺少必需列 {missing}；实际表头: {[_cell_text(h) for h in header]}')

    out: List[ShopGoods] = []
    for r_i, row in enumerate(rows, start=2):
        if not row or not any(v not in (None, '') for v in row):
            continue

        def pick(col: str) -> str:
            i = idx.get(col)
            if i is None or i >= len(row):
                return ''
            return _cell_text(row[i])

        shop = shop_override or pick(COL_SHOP)
        goods_id = pick(COL_GOODS_ID)
        name = pick(COL_NAME)
        if not shop or not goods_id or not name:
            logger.debug('跳过不完整行 row=%d shop=%r goods_id=%r name=%r', r_i, shop, goods_id, name)
            continue

        # 状态列名有多个别名（单表格式「销售状态」/ 分店格式「状态」），逐个尝试
        status = ''
        for alias in COL_STATUS_ALIASES:
            v = pick(alias)
            if v:
                status = v
                break

        out.append(
            ShopGoods(
                shop=shop,
                goods_id=goods_id,
                name=name,
                status=status,
                code=pick(COL_CODE),
                row_index=r_i,
            )
        )
    return out


def load_snapshot(path: Optional[Path] = None) -> GoodsSnapshot:
    """读取导出 xlsx 为 :class:`GoodsSnapshot`。

    支持两种格式（自动识别）：

    1. **单表**：首 sheet 含 ``店铺名称/商品ID/商品名称[/商品编码/销售状态]``
       —— 拼多多后台「商品管理 → 导出」的原始格式。
    2. **多 sheet 分店**：``汇总`` sheet 跳过，其余每个 sheet 是一个店铺，
       表头为 ``状态/商品ID/商品名称[/商品编码/图片]``，**店铺名取 sheet 名**。
       —— 这种格式还能带上「已下架」商品，价值更高。

    表头按列名定位（允许列顺序变化），无可用 sheet 时抛 ``ValueError``。
    """
    if path is None:
        return GoodsSnapshot()

    try:
        import openpyxl  # noqa: PLC0415
    except ImportError as e:  # pragma: no cover
        raise RuntimeError('需要 openpyxl 才能读取店铺商品导出：pip install openpyxl') from e

    wb = openpyxl.load_workbook(str(path), data_only=True)
    items: List[ShopGoods] = []
    errors: List[str] = []

    for ws in wb.worksheets:
        header = next(ws.iter_rows(values_only=True), None) or ()
        cols = {_cell_text(h) for h in header if _cell_text(h)}

        # 单表格式：首 sheet 自带「店铺名称」列
        if COL_SHOP in cols and COL_GOODS_ID in cols and COL_NAME in cols:
            try:
                items.extend(_read_sheet_rows(ws))
            except ValueError as e:
                errors.append(f'{ws.title}: {e}')
            continue

        # 多 sheet 分店格式：有 商品ID/商品名称 但无「店铺名称」→ 用 sheet 名当店铺
        if COL_GOODS_ID in cols and COL_NAME in cols:
            # 「汇总」这类 sheet 没有商品ID列，不会走到这里；保险起见再挡一次
            if ws.title.strip() in ('汇总', '汇总表', 'Summary'):
                continue
            try:
                items.extend(_read_sheet_rows(ws, shop_override=ws.title.strip()))
            except ValueError as e:
                errors.append(f'{ws.title}: {e}')
            continue

        logger.debug('跳过非商品级 sheet: %s（表头=%s）', ws.title, list(cols))

    if not items and errors:
        raise ValueError('无法读取任何商品级 sheet：' + '；'.join(errors))

    # 去重：同一「店铺 + 商品ID」只保留首条（多 sheet 格式可能重复）
    dedup: Dict[str, ShopGoods] = {}
    for it in items:
        dedup.setdefault(it.key(), it)
    items = list(dedup.values())

    snap = GoodsSnapshot(items=items, source_path=path, loaded_at=datetime.now())
    on_sale = sum(1 for it in items if it.is_on_sale)
    logger.info(
        '店铺商品快照: %d 条 / %d 个店铺（在售 %d，已下架 %d）← %s',
        len(snap),
        len(snap.shops),
        on_sale,
        len(snap) - on_sale,
        path.name,
    )
    return snap


def index_by_shop_and_name(snapshot: GoodsSnapshot) -> Dict[str, List[ShopGoods]]:
    """按「店铺\x00商品名（原样）」建索引，用于快速定位同店同名商品。"""
    out: Dict[str, List[ShopGoods]] = {}
    for it in snapshot.items:
        out.setdefault(f'{it.shop}\x00{it.name}', []).append(it)
    return out


def extract_shop_id_from_filename(name: str) -> Optional[str]:
    """从导出文件名里取店铺 ID（12–13 位数字），用于日志/审计对齐。"""
    m = re.search(r'(\d{12,13})', name or '')
    return m.group(1) if m else None


__all__ = [
    'COL_CODE',
    'COL_GOODS_ID',
    'COL_NAME',
    'COL_SHOP',
    'COL_STATUS',
    'GoodsSnapshot',
    'ON_SALE_KEYWORDS',
    'OFF_SALE_KEYWORDS',
    'SOLD_OUT_KEYWORDS',
    'REQUIRED_COLS',
    'ShopGoods',
    'extract_shop_id_from_filename',
    'index_by_shop_and_name',
    'load_snapshot',
    'peek_columns',
    'resolve_export_path',
]
