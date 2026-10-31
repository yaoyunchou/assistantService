"""库存主档 → 店铺商品 决策引擎单测。

重点锁定「不允许下架」的各种情形 —— 这些是防止误下架的安全边界。
"""
from __future__ import annotations

import pytest

from spider.pinduoduo import goods_mapping_store as ms
from spider.pinduoduo.goods_snapshot import GoodsSnapshot, ShopGoods
from spider.pinduoduo.inventory_goods_sync import (
    ACT_BLOCKED,
    ACT_NEVER,
    ACT_NOOP,
    ACT_NO_MAPPING,
    ACT_OFFLINE,
    ACT_PENDING_AUDIT,
    BLOCK_ALREADY_OFFLINE,
    BLOCK_NEVER_AUTO,
    BLOCK_RECENT_ORDER,
    BLOCK_SHOP_NOT_ALLOWED,
    MasterItem,
    build_plan,
    resolve_threshold_config,
    suggest_mappings,
)


# ── 测试数据构造 ────────────────────────────────────────────
def _goods(shop: str, gid: str, name: str, status: str = '在售中', code: str = '') -> ShopGoods:
    return ShopGoods(shop=shop, goods_id=gid, name=name, status=status, code=code)


def _snap(*items: ShopGoods) -> GoodsSnapshot:
    return GoodsSnapshot(items=list(items))


def _master(spu: str, name: str, stock: float, category: str = '食品类') -> MasterItem:
    return MasterItem(spu_id=spu, name=name, stock=stock, category=category)


def _mapping(spu: str, shop: str, gid: str, *, audit: str = ms.AUDIT_CONFIRMED,
             action: str = ms.ACTION_FOLLOW, name: str = '') -> dict:
    return {
        spu: [{
            'shop': shop, 'goods_id': gid, 'shop_name': name or '店铺商品名',
            'master_name': name, 'source': ms.SRC_MANUAL, 'score': 100,
            'audit': audit, 'action': action,
        }]
    }


def _plan(snapshot, masters, mappings, **kw):
    kw.setdefault('threshold', 5)
    kw.setdefault('order_guard_days', 0)
    kw.setdefault('allowed_shops', [])
    return build_plan(snapshot, masters, mappings=mappings, **kw)


# ── 核心安全边界 ────────────────────────────────────────────
class TestNoMappingNeverOffline:
    def test_without_mapping_goes_to_unmapped_not_offline(self):
        """没有映射时绝不下架，只进「待补映射」——下架不可逆，不能猜。"""
        snapshot = _snap(_goods('大鱼精选数码', '101', '洽洽焦糖瓜子200g'))
        masters = [_master('1', '洽洽焦糖瓜子200g', 0)]

        plan = _plan(snapshot, masters, mappings={})
        assert plan.count(ACT_OFFLINE) == 0
        assert plan.count(ACT_NO_MAPPING) == 1
        assert len(plan.unmapped_masters) == 1

    def test_no_mapping_above_threshold_not_listed(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 100)]

        plan = _plan(snapshot, masters, mappings={})
        assert plan.count(ACT_NO_MAPPING) == 0
        assert len(plan.unmapped_masters) == 1
        assert plan.unmapped_masters[0]['needs_action'] is False


class TestAuditGate:
    def test_pending_mapping_not_executed(self):
        """映射未确认 → 待审核，不可执行。"""
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        mappings = _mapping('1', '大鱼精选数码', '101', audit=ms.AUDIT_PENDING)

        plan = _plan(snapshot, masters, mappings)
        assert plan.count(ACT_PENDING_AUDIT) == 1
        assert plan.count(ACT_OFFLINE) == 0
        assert not plan.executable_items

    def test_ignored_mapping_treated_as_pending(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        mappings = _mapping('1', '大鱼精选数码', '101', audit=ms.AUDIT_IGNORED)

        plan = _plan(snapshot, masters, mappings)
        assert plan.count(ACT_OFFLINE) == 0

    def test_confirmed_mapping_executes(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        mappings = _mapping('1', '大鱼精选数码', '101')

        plan = _plan(snapshot, masters, mappings)
        assert plan.count(ACT_OFFLINE) == 1
        assert len(plan.executable_items) == 1
        assert plan.executable_items[0].goods_id == '101'

    def test_never_auto_blocks(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        mappings = _mapping('1', '大鱼精选数码', '101', action=ms.ACTION_NEVER)

        plan = _plan(snapshot, masters, mappings)
        assert plan.count(ACT_NEVER) == 1
        assert plan.count(ACT_OFFLINE) == 0


class TestThreshold:
    def test_above_threshold_is_noop(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 6)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_NOOP) == 1
        assert plan.count(ACT_OFFLINE) == 0

    def test_equal_to_threshold_triggers(self):
        """边界：库存 == 阈值 应触发（语义为「小于等于」）。"""
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 5)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'), threshold=5)
        assert plan.count(ACT_OFFLINE) == 1

    def test_zero_stock_triggers(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'), threshold=0)
        assert plan.count(ACT_OFFLINE) == 1

    def test_empty_stock_is_noop(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', None)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_OFFLINE) == 0
        assert '库存为空' in plan.items[0].note


class TestCategoryThreshold:
    def test_category_override_wins(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 3, category='食品类')]
        mappings = _mapping('1', '大鱼精选数码', '101')

        # 全局阈值 5 会触发；食品类覆盖为 1 则不触发
        plan = _plan(snapshot, masters, mappings, threshold=5,
                     thresholds_by_category={'食品类': 1})
        assert plan.count(ACT_OFFLINE) == 0
        assert plan.items[0].threshold == 1.0

    def test_category_override_can_lower_threshold(self):
        """分类阈值也可以比全局更严格。"""
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 3, category='护肤类')]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'),
                     threshold=0, thresholds_by_category={'护肤类': 5})
        assert plan.count(ACT_OFFLINE) == 1

    def test_category_substring_matches(self):
        """主档分类值是列表文本（如 ['食品类']），应能被子串匹配到。"""
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [MasterItem(spu_id='1', name='A商品', stock=0, category="['食品类']")]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'),
                     threshold=5, thresholds_by_category={'食品类': 0})
        assert plan.count(ACT_OFFLINE) == 1

    def test_resolve_config_parses_json(self):
        thr, by_cat = resolve_threshold_config(5, '{"食品类":2,"护肤类":0}')
        assert thr == 5.0
        assert by_cat == {'食品类': 2.0, '护肤类': 0.0}

    def test_resolve_config_bad_json_is_safe(self):
        thr, by_cat = resolve_threshold_config(3, 'not-json')
        assert thr == 3.0
        assert by_cat == {}


class TestSafetyGuards:
    def test_recent_order_blocks_offline(self):
        """「库存该没了却还在出单」是数据问题，必须拦下并告警。"""
        snapshot = _snap(_goods('大鱼精选数码', '101', '洽洽焦糖瓜子200g'))
        masters = [_master('1', '洽洽焦糖瓜子200g', 0)]
        plan = build_plan(
            snapshot, masters,
            mappings=_mapping('1', '大鱼精选数码', '101'),
            threshold=5, order_guard_days=3,
            recent_order_titles={'洽洽焦糖瓜子200g'},
        )
        assert plan.count(ACT_BLOCKED) == 1
        assert plan.items[0].block_reason == BLOCK_RECENT_ORDER
        assert plan.count(ACT_OFFLINE) == 0

    def test_shop_not_in_whitelist_blocks(self):
        snapshot = _snap(_goods('乐品小卖铺', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '乐品小卖铺', '101'),
                     allowed_shops=['大鱼精选数码'])
        assert plan.count(ACT_BLOCKED) == 1
        assert plan.items[0].block_reason == BLOCK_SHOP_NOT_ALLOWED

    def test_shop_in_whitelist_passes(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'),
                     allowed_shops=['大鱼精选数码'])
        assert plan.count(ACT_OFFLINE) == 1

    def test_already_offline_is_noop(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品', status='已下架'))
        masters = [_master('1', 'A商品', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_NOOP) == 1
        assert plan.items[0].block_reason == BLOCK_ALREADY_OFFLINE
        assert plan.count(ACT_OFFLINE) == 0

    def test_max_per_run_limits_executable(self):
        snapshot = _snap(
            _goods('大鱼精选数码', '101', 'A商品'),
            _goods('大鱼精选数码', '102', 'B商品'),
            _goods('大鱼精选数码', '103', 'C商品'),
        )
        masters = [
            _master('1', 'A商品', 0),
            _master('2', 'B商品', 0),
            _master('3', 'C商品', 0),
        ]
        mappings = {
            **_mapping('1', '大鱼精选数码', '101'),
            **_mapping('2', '大鱼精选数码', '102'),
            **_mapping('3', '大鱼精选数码', '103'),
        }
        plan = _plan(snapshot, masters, mappings, max_per_run=2)
        assert len(plan.executable_items) == 2
        assert plan.count(ACT_BLOCKED) == 1

    def test_missing_goods_in_snapshot_is_blocked(self):
        """映射指向的商品不在导出里（可能已删除），不能当成可执行。"""
        snapshot = _snap(_goods('大鱼精选数码', '999', '其他商品'))
        masters = [_master('1', 'A商品', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_OFFLINE) == 0
        assert plan.count(ACT_BLOCKED) == 1
        assert plan.items[0].block_reason == 'goods_not_found'


class TestSpecGuardOnExecution:
    """店铺改标题后同一 goodsId 可能已不是同一商品 → 必须硬阻断。"""

    def test_flavor_change_blocks_execution(self):
        # 映射指向的商品，其当前店铺标题已是不同口味
        snapshot = _snap(_goods('大鱼精选数码', '101', '洽洽山核桃瓜子200g'))
        masters = [_master('1', '洽洽焦糖瓜子200g', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_OFFLINE) == 0
        assert plan.items[0].block_reason == 'spec_mismatch'
        assert '口味' in (plan.items[0].note or '') or '差异段' in (plan.items[0].note or '')

    def test_size_change_blocks_execution(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', '丽芝士纳宝帝奶酪威化饼干56g'))
        masters = [_master('1', '丽芝士纳宝帝奶酪威化饼干200g', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_OFFLINE) == 0
        assert plan.items[0].block_reason == 'spec_mismatch'

    def test_identical_name_passes(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', '小零君山药沙琪玛370g'))
        masters = [_master('1', '小零君山药沙琪玛370g', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        assert plan.count(ACT_OFFLINE) == 1
        assert plan.items[0].spec_warning is None


class TestOneToMany:
    def test_one_master_maps_to_multiple_shops(self):
        """同一款货铺多店是常态（实测 38 组），库存低时应全部下架。"""
        snapshot = _snap(
            _goods('店铺A', '101', '同款商品'),
            _goods('店铺B', '202', '同款商品'),
        )
        masters = [_master('1', '同款商品', 0)]
        mappings = {'1': [
            {'shop': '店铺A', 'goods_id': '101', 'audit': ms.AUDIT_CONFIRMED, 'action': ms.ACTION_FOLLOW},
            {'shop': '店铺B', 'goods_id': '202', 'audit': ms.AUDIT_CONFIRMED, 'action': ms.ACTION_FOLLOW},
        ]}
        plan = _plan(snapshot, masters, mappings)
        assert plan.count(ACT_OFFLINE) == 2
        assert {it.goods_id for it in plan.executable_items} == {'101', '202'}

    def test_mixed_audit_only_confirmed_executes(self):
        snapshot = _snap(
            _goods('店铺A', '101', '同款商品'),
            _goods('店铺B', '202', '同款商品'),
        )
        masters = [_master('1', '同款商品', 0)]
        mappings = {'1': [
            {'shop': '店铺A', 'goods_id': '101', 'audit': ms.AUDIT_CONFIRMED, 'action': ms.ACTION_FOLLOW},
            {'shop': '店铺B', 'goods_id': '202', 'audit': ms.AUDIT_PENDING, 'action': ms.ACTION_FOLLOW},
        ]}
        plan = _plan(snapshot, masters, mappings)
        assert plan.count(ACT_OFFLINE) == 1
        assert plan.count(ACT_PENDING_AUDIT) == 1


class TestPlanSerialization:
    def test_to_dict_shape(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 0)]
        plan = _plan(snapshot, masters, _mapping('1', '大鱼精选数码', '101'))
        d = plan.to_dict()

        assert set(d) >= {
            'generated_at', 'apply_enabled', 'config', 'counts',
            'block_stats', 'items', 'unmapped_masters', 'errors',
        }
        assert d['counts']['executable'] == 1
        assert d['apply_enabled'] is False
        assert d['items'][0]['executable'] is True


class TestSuggestMappings:
    def test_exact_name_match_suggested(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', '小零君薯片120g'))
        masters = [_master('1', '小零君薯片120g', 10)]
        sug = suggest_mappings(snapshot, masters, existing={})
        assert len(sug) == 1
        assert sug[0]['goods_id'] == '101'
        assert sug[0]['audit'] == ms.AUDIT_PENDING  # 必须待审核
        assert sug[0]['source'] == ms.SRC_EXACT

    def test_fullwidth_variant_matched_by_normalization(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', '小零君(椒香味)238g'))
        masters = [_master('1', '小零君（椒香味）238g', 10)]
        sug = suggest_mappings(snapshot, masters, existing={})
        assert len(sug) == 1
        assert sug[0]['source'] == ms.SRC_NORMALIZED

    def test_existing_mapping_not_overwritten(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', 'A商品'))
        masters = [_master('1', 'A商品', 10)]
        existing = _mapping('1', '大鱼精选数码', '999')
        sug = suggest_mappings(snapshot, masters, existing=existing)
        assert sug == []

    def test_no_suggestion_for_unrelated_names(self):
        snapshot = _snap(_goods('大鱼精选数码', '101', '卫龙魔芋爽香辣味50g'))
        masters = [_master('1', '可复美小水膜7片装礼盒', 10)]
        sug = suggest_mappings(snapshot, masters, existing={})
        assert sug == []
