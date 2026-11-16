"""店铺商品快照（ERP 接口版）单测。

不再读 Excel，改为解析 ERP `mall_goods_list` 接口返回的记录。
重点覆盖两条**实测踩过的坑**：

1. ``status`` 入参不生效 —— 传 onSale/offSale 返回集合并不互斥，
   必须按记录里的 ``goodsStatus`` 判定；
2. ``soldOut`` 仍在架 —— 若当作下架处理，会漏掉"库存为 0 但货架仍在展示"
   的商品，库存策略就失效了。
"""
from __future__ import annotations

from datetime import datetime

import pytest

from spider.pinduoduo.goods_snapshot import (
    ON_SHELF_STATUSES,
    STATUS_ON_SALE,
    STATUS_SOLD_OUT,
    STATUS_LABELS,
    GoodsSnapshot,
    ShopGoods,
    fetch_snapshot,
    list_shops,
)


# ── 假 Page：模拟 page.evaluate 的两种调用 ──────────────────
class _FakePage:
    """按 JS 内容返回不同结果，模拟 Playwright Page.evaluate。"""

    def __init__(self, goods=None, shops=None, errors=None, url='https://mms.pinduoduo.com/erp/goods/platform-goods'):
        self._goods = goods or []
        self._shops = shops or []
        self._errors = errors or []
        self.url = url
        self.calls = []

    def evaluate(self, script, arg=None):
        self.calls.append({'script': script[:40], 'arg': arg})
        if 'mallDTOList' in script:
            return {'ok': True, 'shops': self._shops}
        # FETCH_ALL_JS
        return {'items': self._goods, 'errors': self._errors, 'pages': 1}

    def goto(self, *a, **kw):
        self.url = 'https://mms.pinduoduo.com/erp/goods/platform-goods'

    def wait_for_timeout(self, ms):
        return None


def _goods(goods_id, name, shop='大鱼精选数码', mall_id=293945707,
           status='onSale', code=''):
    return {
        'platformGoodsId': goods_id,
        'platformGoodsName': name,
        'platformGoodsOuterId': code,
        'mallId': mall_id,
        'mallName': shop,
        'goodsStatus': status,
    }


class TestShopGoodsStatus:
    def test_on_sale_flag_for_onsale(self):
        assert ShopGoods('店', '1', 'A', STATUS_ON_SALE).is_on_sale is True

    def test_sold_out_is_not_on_shelf(self):
        """soldOut = 已下架（用户 2026-11-07 确认），不算在架。

        回归：早期版本把 soldOut 当在架，导致 124 个已下架商品被列为"待下架"。
        """
        assert ShopGoods('店', '1', 'A', STATUS_SOLD_OUT).is_on_sale is False

    def test_chinese_off_shelf_labels(self):
        """中文文案「已下架/已售罄」也不算在架。"""
        for label in ('已下架', '下架', '已售罄', '售罄', '仓库中'):
            assert ShopGoods('店', '1', 'A', label).is_on_sale is False, label

    def test_chinese_on_sale_labels(self):
        for label in ('在售中', '在售', '销售中', '上架'):
            assert ShopGoods('店', '1', 'A', label).is_on_sale is True, label

    def test_delete_is_not_on_shelf(self):
        assert ShopGoods('店', '1', 'A', 'delete').is_on_sale is False

    def test_empty_status_is_not_on_shelf(self):
        assert ShopGoods('店', '1', 'A', '').is_on_sale is False

    def test_unknown_status_is_not_on_shelf(self):
        assert ShopGoods('店', '1', 'A', 'draft').is_on_sale is False

    def test_on_shelf_statuses_only_onsale(self):
        assert set(ON_SHELF_STATUSES) == {STATUS_ON_SALE}

    def test_status_labels_cover_all(self):
        for s in (STATUS_ON_SALE, STATUS_SOLD_OUT, 'delete'):
            assert s in STATUS_LABELS


class TestShopGoodsKey:
    def test_key_contains_shop_and_goods_id(self):
        g = ShopGoods('大鱼精选数码', '101', 'A', 'onSale')
        assert g.key() == '大鱼精选数码\x00101'

    def test_same_goods_id_different_shop_are_distinct(self):
        """同款货跨店铺设很常见，键必须带店铺维。"""
        a = ShopGoods('大鱼精选数码', '101', 'A', 'onSale')
        b = ShopGoods('乐品小卖铺', '101', 'A', 'onSale')
        assert a.key() != b.key()

    def test_to_dict_shape(self):
        d = ShopGoods('店', '1', 'A', 'onSale', code='C1', shop_id='99').to_dict()
        assert d['shop'] == '店'
        assert d['goods_id'] == '1'
        assert d['status'] == 'onSale'
        assert d['status_label'] == '在售中'
        assert d['is_on_sale'] is True
        assert d['shop_id'] == '99'


class TestGoodsSnapshot:
    def test_len_counts_items(self):
        snap = GoodsSnapshot(items=[
            ShopGoods('店', '1', 'A', 'onSale'),
            ShopGoods('店', '2', 'B', 'delete'),
        ])
        assert len(snap) == 2

    def test_shops_dedup_and_order(self):
        snap = GoodsSnapshot(items=[
            ShopGoods('店A', '1', 'A', 'onSale'),
            ShopGoods('店B', '2', 'B', 'onSale'),
            ShopGoods('店A', '3', 'C', 'onSale'),
        ])
        assert snap.shops == ['店A', '店B']

    def test_shop_counts(self):
        snap = GoodsSnapshot(items=[
            ShopGoods('店A', '1', 'A', 'onSale'),
            ShopGoods('店B', '2', 'B', 'onSale'),
            ShopGoods('店A', '3', 'C', 'onSale'),
        ])
        assert snap.shop_counts() == {'店A': 2, '店B': 1}

    def test_on_sale_items_excludes_sold_out_and_delete(self):
        """回归：soldOut 已下架，不应出现在在售集合里。"""
        snap = GoodsSnapshot(items=[
            ShopGoods('店', '1', 'A', 'onSale'),
            ShopGoods('店', '2', 'B', 'soldOut'),
            ShopGoods('店', '3', 'C', 'delete'),
        ])
        ids = {g.goods_id for g in snap.on_sale_items()}
        assert ids == {'1'}

    def test_empty_snapshot(self):
        snap = GoodsSnapshot()
        assert len(snap) == 0
        assert snap.shops == []
        assert snap.on_sale_items() == []


class TestFetchSnapshot:
    def test_parses_interface_records(self):
        page = _FakePage(goods=[
            _goods('101', 'A商品', status='onSale'),
            _goods('102', 'B商品', status='delete'),
        ])
        snap = fetch_snapshot(page)

        assert len(snap) == 2
        assert snap.source == 'erp_api'
        assert snap.loaded_at is not None
        by_id = {g.goods_id: g for g in snap.items}
        assert by_id['101'].is_on_sale is True
        assert by_id['102'].is_on_sale is False
        assert by_id['101'].shop == '大鱼精选数码'
        assert by_id['101'].shop_id == '293945707'

    def test_status_param_not_relied_upon(self):
        """`status` 入参不生效：同一商品同时出现在两批里也只保留一条。"""
        page = _FakePage(goods=[
            _goods('101', 'A', status='onSale'),
            _goods('101', 'A', status='onSale'),   # 重复记录
        ])
        snap = fetch_snapshot(page)
        assert len(snap) == 1

    def test_dedup_key_includes_shop(self):
        """同一 goodsId 在不同店铺必须都保留。"""
        page = _FakePage(goods=[
            _goods('101', 'A', shop='大鱼精选数码', mall_id=1),
            _goods('101', 'A', shop='乐品小卖铺', mall_id=2),
        ])
        snap = fetch_snapshot(page)
        assert len(snap) == 2
        assert set(snap.shops) == {'大鱼精选数码', '乐品小卖铺'}

    def test_skips_incomplete_rows(self):
        page = _FakePage(goods=[
            _goods('101', 'A'),
            {'platformGoodsId': '', 'platformGoodsName': '无ID', 'mallName': '店', 'goodsStatus': 'onSale'},
            {'platformGoodsId': '103', 'platformGoodsName': '', 'mallName': '店', 'goodsStatus': 'onSale'},
            {'platformGoodsId': '104', 'platformGoodsName': '无店', 'mallName': '', 'goodsStatus': 'onSale'},
        ])
        snap = fetch_snapshot(page)
        assert [g.goods_id for g in snap.items] == ['101']

    def test_numeric_goods_id_becomes_int_string(self):
        page = _FakePage(goods=[
            _goods(1014749848037, 'A'),
        ])
        snap = fetch_snapshot(page)
        assert snap.items[0].goods_id == '1014749848037'

    def test_empty_result_returns_empty_snapshot(self):
        page = _FakePage(goods=[])
        snap = fetch_snapshot(page)
        assert len(snap) == 0
        assert snap.source == 'erp_api'

    def test_navigates_when_not_on_mms_domain(self):
        page = _FakePage(goods=[_goods('101', 'A')], url='about:blank')
        snap = fetch_snapshot(page)
        assert len(snap) == 1
        assert 'mms.pinduoduo.com' in page.url

    def test_requires_page(self):
        with pytest.raises(RuntimeError):
            fetch_snapshot(None)


class TestListShops:
    def test_returns_shops(self):
        page = _FakePage(shops=[
            {'mallId': 293945707, 'mallName': '大鱼精选数码'},
            {'mallId': 901344969, 'mallName': '乐品小卖铺'},
        ])
        shops = list_shops(page)
        assert len(shops) == 2
        assert shops[1]['mallName'] == '乐品小卖铺'

    def test_returns_empty_on_error(self):
        class _Broken:
            url = ''
            def evaluate(self, script, arg=None):
                raise RuntimeError('boom')
        assert list_shops(_Broken()) == []
