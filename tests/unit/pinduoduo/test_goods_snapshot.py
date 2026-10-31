"""店铺商品快照读取单测。

覆盖两种真实导出格式，以及一个**实测踩过的坑**：
某些 xlsx 缺少 ``<dimension>`` 记录，openpyxl 的 ``read_only=True`` 会把
sheet 误报成 1 行 1 列，导致有数据的文件被判为空表。
"""
from __future__ import annotations

import openpyxl
import pytest

from spider.pinduoduo.goods_snapshot import (
    GoodsSnapshot,
    ShopGoods,
    load_snapshot,
    peek_columns,
    resolve_export_path,
)


# ── 构造测试用 xlsx ─────────────────────────────────────────
def _write_single_sheet(path, rows):
    """单表格式：店铺名称/商品ID/商品名称/商品编码/销售状态。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['店铺名称', '商品ID', '商品名称', '商品编码', '销售状态'])
    for r in rows:
        ws.append(list(r))
    wb.save(path)
    return path


def _write_multi_sheet(path, by_shop):
    """多 sheet 分店格式：汇总 + 每店一个 sheet（状态/商品ID/商品名称/商品编码/图片）。"""
    wb = openpyxl.Workbook()
    summary = wb.active
    summary.title = '汇总'
    summary.append(['店铺名称', 'mallId', '在售', '下架', '合计'])
    summary.append(['某店', 123, 1, 0, 1])

    for shop, rows in by_shop.items():
        ws = wb.create_sheet(shop)
        ws.append(['状态', '商品ID', '商品名称', '商品编码', '图片'])
        for r in rows:
            ws.append(list(r))
    wb.save(path)
    return path


class TestShopGoodsStatus:
    @pytest.mark.parametrize('status,expected', [
        ('在售中', True),
        ('在售', True),
        ('出售中', True),
        ('上架', True),
        ('已下架', False),
        ('下架', False),
        ('仓库中', False),
        ('售罄', True),      # 在架但无货，仍应视为在售，否则会跳过下架
        ('', False),
    ])
    def test_is_on_sale(self, status, expected):
        g = ShopGoods(shop='S', goods_id='1', name='N', status=status)
        assert g.is_on_sale is expected

    def test_key_is_shop_plus_goods_id(self):
        a = ShopGoods(shop='A', goods_id='1', name='N', status='在售')
        b = ShopGoods(shop='B', goods_id='1', name='N', status='在售')
        assert a.key() != b.key()  # 同商品ID不同店铺是两条


class TestSingleSheetFormat:
    def test_parses_rows(self, tmp_path):
        p = _write_single_sheet(tmp_path / 'single.xlsx', [
            ('店铺A', '101', '商品甲', '', '在售中'),
            ('店铺A', '102', '商品乙', 'C001', '已下架'),
        ])
        snap = load_snapshot(p)
        assert len(snap) == 2
        assert snap.shops == ['店铺A']
        assert len(snap.on_sale_items()) == 1
        assert snap.items[0].goods_id == '101'
        assert snap.items[1].code == 'C001'
        assert snap.items[1].is_on_sale is False

    def test_skips_incomplete_rows(self, tmp_path):
        p = _write_single_sheet(tmp_path / 'single.xlsx', [
            ('店铺A', '101', '商品甲', '', '在售中'),
            ('店铺A', '', '无ID商品', '', '在售中'),
            ('', '103', '无店商品', '', '在售中'),
        ])
        snap = load_snapshot(p)
        assert len(snap) == 1

    def test_double_precision_id_not_scientific(self, tmp_path):
        """Excel 里 12–13 位数字常被读成 float，不能变成 1.01E+12。"""
        p = _write_single_sheet(tmp_path / 'single.xlsx', [
            ('店铺A', 1014468726352, '商品甲', '', '在售中'),
        ])
        snap = load_snapshot(p)
        assert snap.items[0].goods_id == '1014468726352'


class TestMultiSheetFormat:
    def test_shop_name_comes_from_sheet_title(self, tmp_path):
        p = _write_multi_sheet(tmp_path / 'multi.xlsx', {
            '店铺A': [('在售', '101', '商品甲', None, 'img')],
            '店铺B': [('下架', '201', '商品乙', None, 'img')],
        })
        snap = load_snapshot(p)
        assert len(snap) == 2
        assert set(snap.shops) == {'店铺A', '店铺B'}
        assert snap.items[0].shop == '店铺A'

    def test_summary_sheet_is_skipped(self, tmp_path):
        p = _write_multi_sheet(tmp_path / 'multi.xlsx', {
            '店铺A': [('在售', '101', '商品甲', None, None)],
        })
        snap = load_snapshot(p)
        assert len(snap) == 1  # 汇总 sheet 未混入

    def test_status_column_alias(self, tmp_path):
        """分店格式状态列叫「状态」而非「销售状态」，必须能识别。"""
        p = _write_multi_sheet(tmp_path / 'multi.xlsx', {
            '店铺A': [
                ('在售', '101', '甲', None, None),
                ('下架', '102', '乙', None, None),
            ],
        })
        snap = load_snapshot(p)
        assert len(snap.on_sale_items()) == 1

    def test_dedup_same_shop_and_goods_id(self, tmp_path):
        p = _write_multi_sheet(tmp_path / 'multi.xlsx', {
            '店铺A': [
                ('在售', '101', '甲', None, None),
                ('在售', '101', '甲', None, None),
            ],
        })
        snap = load_snapshot(p)
        assert len(snap) == 1


class TestPeekColumns:
    def test_accepts_goods_sheet(self, tmp_path):
        p = _write_single_sheet(tmp_path / 'a.xlsx', [('S', '1', 'N', '', '在售')])
        cols = peek_columns(p)
        assert '商品ID' in cols
        assert '商品名称' in cols

    def test_rejects_summary_only_file(self, tmp_path):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['店铺名称', 'mallId', '在售', '下架', '合计'])
        ws.append(['某店', 1, 2, 3, 5])
        p = tmp_path / 'summary.xlsx'
        wb.save(p)
        with pytest.raises(ValueError):
            peek_columns(p)

    def test_works_without_dimension_record(self, tmp_path):
        """回归：缺 dimension 记录的 xlsx 不能让 read_only 模式误判为空表。"""
        p = _write_single_sheet(tmp_path / 'plain.xlsx', [('S', '101', 'N', '', '在售')])

        # 先确认普通模式能读到
        wb = openpyxl.load_workbook(str(p), data_only=True)
        assert wb.worksheets[0].max_row == 2
        wb.close()

        # 关键：peek_columns 必须也能读到（内部不得使用 read_only=True）
        cols = peek_columns(p)
        assert '商品ID' in cols


class TestResolveExportPath:
    def test_explicit_path_wins(self, tmp_path):
        p = _write_single_sheet(tmp_path / 'explicit.xlsx', [('S', '1', 'N', '', '在售')])
        got = resolve_export_path(str(p), str(tmp_path))
        assert got == p

    def test_skips_summary_and_picks_goods_file(self, tmp_path):
        """回归：目录里同时有汇总表和商品表时，必须挑商品表（不能只看修改时间）。"""
        goods = _write_single_sheet(tmp_path / 'goods.xlsx', [('S', '1', 'N', '', '在售')])

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['店铺名称', 'mallId', '在售', '下架', '合计'])
        wb.save(tmp_path / 'summary.xlsx')

        # 让汇总表成为「最新」的文件（这正是踩过的坑）
        import os
        import time
        time.sleep(0.01)
        os.utime(tmp_path / 'summary.xlsx', None)

        got = resolve_export_path('', str(tmp_path))
        assert got == goods

    def test_returns_none_when_no_goods_file(self, tmp_path):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['店铺名称', 'mallId'])
        wb.save(tmp_path / 'summary.xlsx')
        assert resolve_export_path('', str(tmp_path)) is None

    def test_returns_none_for_missing_dir(self, tmp_path):
        assert resolve_export_path('', str(tmp_path / 'nope')) is None


class TestGoodsSnapshotHelpers:
    def test_shop_counts_sorted_desc(self):
        snap = GoodsSnapshot(items=[
            ShopGoods(shop='A', goods_id='1', name='N', status='在售'),
            ShopGoods(shop='B', goods_id='2', name='N', status='在售'),
            ShopGoods(shop='B', goods_id='3', name='N', status='在售'),
        ])
        counts = snap.shop_counts()
        assert list(counts.items())[0] == ('B', 2)

    def test_empty_snapshot(self):
        snap = load_snapshot(None)
        assert len(snap) == 0
        assert snap.shops == []
