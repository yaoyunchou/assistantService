"""库存主档 → 店铺商品同步：名称归一与规格校验单测。

这些测试锁定「哪些匹配可以做、哪些绝对不行」的边界 ——
下架不可逆，这些不变量一旦被放松就会造成误下架。
"""
from __future__ import annotations

import pytest

from spider.pinduoduo.goods_name_utils import (
    extract_specs,
    has_spec_mismatch,
    norm_name,
    norm_name_stripped,
    similarity,
    specs_compatible,
)


class TestNormName:
    def test_fullwidth_and_spaces_collapsed(self):
        assert norm_name('小零君 山药沙琪玛370g') == norm_name('小零君山药沙琪玛370g')

    def test_fullwidth_parens_equivalent(self):
        # 全角括号与半角括号应归一为同一键
        assert norm_name('小零君（椒香味）238g') == norm_name('小零君(椒香味)238g')

    def test_does_not_strip_brand_prefix(self):
        """保守档**不**剥离营销词，避免把不同店铺的不同货误并为同一商品。"""
        assert norm_name('乐沙儿嘟可爱棉签500支') != norm_name('嘟可爱棉签500支')

    def test_case_insensitive(self):
        assert norm_name('HBN面膜') == norm_name('hbn面膜')

    def test_empty_safe(self):
        assert norm_name('') == ''
        assert norm_name(None) == ''


class TestNormNameStripped:
    def test_removes_bracket_prefix(self):
        assert norm_name_stripped('【27年4月到期刮码】匠品眉笔') == norm_name_stripped('匠品眉笔')

    def test_removes_noise_words(self):
        assert norm_name_stripped('乐沙儿代购洗脸巾') == norm_name_stripped('洗脸巾')

    def test_still_distinguishes_flavor(self):
        assert norm_name_stripped('小零君薯片番茄味') != norm_name_stripped('小零君薯片黄瓜味')


class TestSpecs:
    def test_extract_sizes_and_powers(self):
        s = extract_specs('机乐堂迷你30W氮化镓充电器200g')
        assert '30w' in s['powers']
        assert '200g' in s['sizes']

    def test_extract_flavor(self):
        s = extract_specs('洽洽焦糖瓜子200g')
        assert '焦糖' in s['flavors']

    def test_size_mismatch_blocks(self):
        """实测误匹配样本：200g vs 56g 是不同规格，必须拦下。"""
        ok, reason = specs_compatible('丽芝士纳宝帝奶酪威化饼干200g', '丽芝士纳宝帝奶酪威化饼干56g')
        assert ok is False
        assert '规格' in reason

    def test_flavor_mismatch_blocks(self):
        """实测误匹配样本：焦糖 vs 山核桃，相似度 0.76 但绝非同一商品。"""
        ok, reason = specs_compatible('洽洽焦糖瓜子200g', '洽洽山核桃瓜子200g')
        assert ok is False
        assert '口味' in reason

    def test_power_mismatch_blocks(self):
        ok, _ = specs_compatible('机乐堂30W充电器', '机乐堂60W充电器')
        assert ok is False

    def test_same_spec_passes(self):
        ok, reason = specs_compatible('小零君山药沙琪玛370g', '小零君山药沙琪玛370g')
        assert ok is True
        assert reason is None

    def test_missing_spec_on_one_side_passes(self):
        """一方未写规格时不判定该维度，避免因信息不全误杀。"""
        ok, _ = specs_compatible('小零君薯片', '小零君薯片120g')
        assert ok is True

    def test_has_spec_mismatch_helper(self):
        assert has_spec_mismatch('洽洽焦糖瓜子200g', '洽洽山核桃瓜子200g') is not None
        assert has_spec_mismatch('洽洽焦糖瓜子200g', '洽洽焦糖瓜子200g') is None


class TestSimilarity:
    def test_high_similarity_for_same_product(self):
        assert similarity('小零君冻干草莓38g', '小零君冻干草莓38g') == 1.0

    def test_low_similarity_for_different(self):
        assert similarity('洽洽焦糖瓜子200g', '卫龙魔芋爽香辣味50g') < 0.5

    def test_known_trap_pair_still_scores_high(self):
        """记录这个「危险样本」：相似度高但不该自动匹配。

        它的存在正是为什么 similarity 不参与自动决策，而必须叠加规格校验。
        """
        assert similarity('洽洽焦糖瓜子200g', '洽洽山核桃瓜子200g') > 0.7
