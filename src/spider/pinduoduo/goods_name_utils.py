"""商品名归一化：用于「库存主档 ↔ 店铺商品」对齐。

分两档，语义不同，不要混用：

- :func:`norm_name`：**保守**。只做全半角归一、去空白、去标点。能对上说明商品名基本相同。
- :func:`norm_name_stripped`：**激进**。在保守档基础上去掉营销词与【】内容。

对齐策略里：
- ``保守档`` 命中 → 视为高置信，可参与自动决策；
- ``激进档`` 命中 → 仅作建议候选，需人工审核；
- 模糊匹配（:func:`similarity`）**永不用于自动执行**，只用于列出「疑似」供人判断。

为什么不把模糊匹配放进自动流程：
实测样本 ``洽洽焦糖瓜子200g`` 与 ``洽洽山核桃瓜子200g`` 相似度 0.76，
``王小卤虎皮凤爪68g(卤香味)`` 与 ``小零君酱卤虎皮凤爪(卤香味)105g`` 相似度 0.62，
均通过 0.6 阈值但业务上是**不同商品**（不同口味 / 不同品牌规格）。
下架不可逆，不能用相似度驱动。
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Dict, Optional, Set, Tuple

# 营销词 / 店铺前缀 / 包装话术：归一化时剔除（仅激进档）
NOISE_WORDS = (
    '乐沙儿', '嘟可爱', '代购', '专柜', '正品', '现货', '秒发', '刮码', '国内',
    '包邮', '新款', '同款', '官方', '旗舰店', '旗舰', '授权', '直营',
    '送替换', '买一送一', '拍下立减', '限时', '特价', '清仓',
)

# 需要剔除的标点（含全角形式，NFKC 后多数已转半角）
_PUNCT_RE = re.compile(r'[()\[\]<>《》「」"\'~\-—_/\\|,，。、:：;；!！?？*×+]')

# 规格片段：数值 + 单位，如 200g / 1.2米 / 500ml / 60片 / 5对
_SPEC_RE = re.compile(
    r'\d+(?:\.\d+)?\s*'
    r'(?:ml|l|g|kg|mg|片|抽|支|条|包|袋|瓶|罐|盒|对|枚|粒|只|套|米|cm|mm|寸|号|入|装)',
    re.IGNORECASE,
)

# 功率片段：30W / 60w / 100W
_POWER_RE = re.compile(r'\d+(?:\.\d+)?\s*w(?![a-z])', re.IGNORECASE)

# 颜色词：用于规格一致性校验（长词优先，避免「白」抢先匹配「雪山白」）
COLOR_WORDS = (
    '远峰蓝', '星空黑', '雪山白', '冰晶黑', '冰晶白', '玫瑰金', '樱花粉', '薄荷绿', '雾霾蓝',
    '白', '黑', '蓝', '粉', '橙', '红', '绿', '紫', '黄', '灰', '金', '银', '青', '棕',
)

# 口味/香型词：用于规格一致性校验（不同口味是不同商品）
FLAVOR_WORDS = (
    '原味', '香辣', '麻辣', '酸辣', '椒香', '卤香', '焦糖', '蜂蜜', '抹茶', '巧克力',
    '草莓', '蓝莓', '芒果', '葡萄', '水蜜桃', '白桃', '柠檬', '芝士', '奶油', '酸奶',
    '海盐', '山椒', '番茄', '黄瓜', '烧烤', '蟹香', '黄油', '芥末', '玫瑰', '茉莉',
    '人参', '芦荟', '绿茶', '红茶', '柚子', '樱桃', '香草', '薄荷', '蟹味', '牛肉',
    '山核桃', '核桃', '五香', '藤椒', '蒜香', '香甜', '清甜', '奶香', '果香',
)


def nfkc(s: str) -> str:
    """全角→半角、兼容字符归一。"""
    return unicodedata.normalize('NFKC', s or '')


def norm_name(s: str) -> str:
    """保守归一：全半角 + 去空白 + 去标点 + 小写。

    这是**判断「是否同一商品」的基准**。不做营销词剥离，避免把
    「乐沙儿A」与「A」误判为同一商品（它们可能是不同店铺的不同货）。
    """
    t = nfkc(s)
    t = re.sub(r'[\s\u3000\u00a0]+', '', t)
    t = _PUNCT_RE.sub('', t)
    return t.lower()


def norm_name_stripped(s: str) -> str:
    """激进归一：在 :func:`norm_name` 基础上去掉【】内容、到期说明与营销词。

    仅用于「建议候选」，结果必须人工审核后才能进入自动流程。
    """
    t = nfkc(s)
    t = re.sub(r'【[^】]*】', '', t)           # 【27年4月到期刮码】这类前缀
    t = re.sub(r'\[[^\]]*\]', '', t)
    t = re.sub(r'\([^)]*到期[^)]*\)', '', t)   # (27年4月到期)
    for w in NOISE_WORDS:
        t = t.replace(w, '')
    t = re.sub(r'[\s\u3000\u00a0]+', '', t)
    t = _PUNCT_RE.sub('', t)
    return t.lower()


def similarity(a: str, b: str) -> float:
    """两个名称的相似度（0–1，基于激进归一名）。**仅供人工参考，不参与自动决策。**"""
    return difflib.SequenceMatcher(None, norm_name_stripped(a), norm_name_stripped(b)).ratio()


def extract_specs(s: str) -> Dict[str, Set[str]]:
    """抽取规格要素，用于**规格一致性校验**。

    返回 ``{'sizes', 'powers', 'colors', 'flavors'}`` 四组。
    下架方向必须校验：``200g`` 与 ``56g`` 是不同商品，
    ``焦糖味`` 与 ``山核桃味`` 是不同商品，错配即误下架。
    """
    t = nfkc(s)
    sizes = {m.group(0).replace(' ', '').lower() for m in _SPEC_RE.finditer(t)}
    powers = {m.group(0).replace(' ', '').lower() for m in _POWER_RE.finditer(t)}
    colors = {c for c in COLOR_WORDS if c in t}
    flavors = {f for f in FLAVOR_WORDS if f in t}
    return {'sizes': sizes, 'powers': powers, 'colors': colors, 'flavors': flavors}


def differing_modifiers(a: str, b: str) -> Optional[Tuple[str, str]]:
    """检测两个名称的**修饰段差异**（确定性规则，不依赖词表）。

    做法：归一名后剥掉最长公共前缀与后缀，若**两侧都还有实质内容**，
    说明是「同一个主干套了不同修饰」——即不同商品。

    这个规则能抓到词表覆盖不到的情况，例如::

        洽洽焦糖瓜子200g    vs  洽洽山核桃瓜子200g
          → 剥掉「洽洽」+「瓜子200g」后剩「焦糖」 vs 「山核桃」→ 冲突

        小零君薯片          vs  小零君薯片120g
          → 剥掉公共部分后剩 '' vs '120g'，只有单侧有内容 → 视为「补充规格」，不冲突

    返回 ``(a 的修饰段, b 的修饰段)``；不冲突返回 ``None``。
    """
    na, nb = norm_name(a), norm_name(b)
    if not na or not nb:
        return None
    if na == nb:
        return None

    # 最长公共前缀
    i = 0
    limit = min(len(na), len(nb))
    while i < limit and na[i] == nb[i]:
        i += 1
    # 最长公共后缀（不与前缀重叠）
    j = 0
    while j < limit - i and na[len(na) - 1 - j] == nb[len(nb) - 1 - j]:
        j += 1

    rem_a = na[i:len(na) - j] if j else na[i:]
    rem_b = nb[i:len(nb) - j] if j else nb[i:]

    if not rem_a or not rem_b:
        # 单侧有内容 = 只是补充/省略了信息（如省略规格），不算冲突
        return None
    return rem_a, rem_b


def specs_compatible(a: str, b: str) -> Tuple[bool, Optional[str]]:
    """规格一致性校验。返回 ``(是否兼容, 不兼容原因)``。

    规则：
      1. **双方都出现的规格维度必须一致**；一方缺失则该维度不参与判定
         （避免因一方未写规格而误杀）。
      2. 若归一名剥掉公共主干后**两侧都还有实质修饰段**，视为不同商品
         （覆盖词表抓不到的口味/系列差异，见 :func:`differing_modifiers`）。
    """
    sa, sb = extract_specs(a), extract_specs(b)

    for key, label in (
        ('sizes', '规格'),
        ('powers', '功率'),
        ('colors', '颜色'),
        ('flavors', '口味'),
    ):
        va, vb = sa[key], sb[key]
        if not va or not vb:
            continue
        if not (va & vb):
            return False, (
                f'{label}不一致（主档 {"/".join(sorted(va))} vs 店铺 {"/".join(sorted(vb))}）'
            )

    diff = differing_modifiers(a, b)
    if diff:
        return False, f'名称差异段不一致（主档「{diff[0]}」vs 店铺「{diff[1]}」）'

    return True, None


def has_spec_mismatch(a: str, b: str) -> Optional[str]:
    """:func:`specs_compatible` 的便捷封装：兼容返回 None，否则返回原因。"""
    ok, reason = specs_compatible(a, b)
    return None if ok else reason


__all__ = [
    'COLOR_WORDS',
    'FLAVOR_WORDS',
    'NOISE_WORDS',
    'extract_specs',
    'has_spec_mismatch',
    'nfkc',
    'norm_name',
    'norm_name_stripped',
    'similarity',
    'specs_compatible',
]
