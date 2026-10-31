"""库存主档 → 店铺商品 映射表（本方案的中枢）。

为什么必须有这一层：实测飞书主档 224 行与店铺在售 268 个商品，
名称归一后仅 30% 可对上，且模糊匹配从 0.95 降到 0.7 只多 2 条 ——
说明缺口是**商品集合不同**，不是命名差异。下架不可逆，
因此不能让下架逻辑直接看名称，必须经由显式映射。

存储沿用 ``inventory_mapping.py`` 的范式：
- 默认文件随包分发（``config/goods_mapping.json``）；
- 可写路径下同名文件覆盖同名键。

映射键：``spuId`` → 若干条店铺商品 {shop, goods_id, ...}。
一个 spuId 对应多个店铺商品是**常态**（同一款货铺多店，实测 38 组）。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from utils.logger import get_logger
from utils.path_helper import get_bundled_data_root, get_project_root, get_safe_data_path

logger = get_logger('PinduoduoGoodsMapping')

TZ_SH = timezone(timedelta(hours=8))

MAPPING_FILE_REL = 'config/goods_mapping.json'

# 匹配来源（写入映射表，决定是否可自动执行）
SRC_MANUAL = '人工'
SRC_EXACT = '自动-精确'
SRC_NORMALIZED = '自动-归一'
SRC_AI = '自动-AI'

# 审核状态：只有 CONFIRMED 才允许进入自动执行
AUDIT_PENDING = '待审核'
AUDIT_CONFIRMED = '已确认'
AUDIT_IGNORED = '已忽略'

# 同步动作
ACTION_FOLLOW = '跟随主档'   # 主档库存低 → 下架
ACTION_NEVER = '永不自动'    # 该商品不参与自动下架

VALID_SOURCES = (SRC_MANUAL, SRC_EXACT, SRC_NORMALIZED, SRC_AI)
VALID_AUDIT = (AUDIT_PENDING, AUDIT_CONFIRMED, AUDIT_IGNORED)
VALID_ACTIONS = (ACTION_FOLLOW, ACTION_NEVER)


def _get_mapping_path() -> Path:
    return get_safe_data_path(MAPPING_FILE_REL)


def _read_mapping_file(path: Path) -> Dict[str, List[Dict[str, Any]]]:
    if not path.exists():
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        raw = data.get('mappings', {})
        if not isinstance(raw, dict):
            return {}
        out: Dict[str, List[Dict[str, Any]]] = {}
        for k, v in raw.items():
            if isinstance(v, list):
                out[str(k).strip()] = [x for x in v if isinstance(x, dict)]
        return out
    except Exception as e:
        logger.warning('加载商品映射失败 %s: %s', path, e)
        return {}


def load_mappings() -> Dict[str, List[Dict[str, Any]]]:
    """加载映射：先读打包/项目内嵌默认文件，再与可写路径合并（后者覆盖同名键）。"""
    bundled_path = get_bundled_data_root() / MAPPING_FILE_REL
    project_path = get_project_root() / MAPPING_FILE_REL
    user_path = _get_mapping_path()

    base = _read_mapping_file(bundled_path)
    if not base and bundled_path != project_path:
        base = _read_mapping_file(project_path)

    resolved = set()
    for p in (bundled_path, project_path):
        try:
            resolved.add(p.resolve())
        except OSError:
            pass
    try:
        user_is_same = user_path.resolve() in resolved
    except OSError:
        user_is_same = False

    if user_is_same:
        return base
    override = _read_mapping_file(user_path)
    return {**base, **override}


def save_mappings(mappings: Dict[str, List[Dict[str, Any]]]) -> bool:
    """保存映射到可写路径。"""
    path = _get_mapping_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = {
            'mappings': mappings,
            'updated_at': datetime.now(tz=TZ_SH).isoformat(),
        }
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info('商品映射已保存，共 %d 个 spuId', len(mappings))
        return True
    except Exception as e:
        logger.exception('保存商品映射失败: %s', e)
        return False


def normalize_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """补全/校正单条映射，保证下游读到的字段类型稳定。"""
    shop = str(entry.get('shop') or '').strip()
    goods_id = str(entry.get('goods_id') or '').strip()
    src = str(entry.get('source') or SRC_MANUAL).strip()
    audit = str(entry.get('audit') or AUDIT_PENDING).strip()
    action = str(entry.get('action') or ACTION_FOLLOW).strip()
    try:
        score = float(entry.get('score') or 0)
    except (TypeError, ValueError):
        score = 0.0
    return {
        'shop': shop,
        'goods_id': goods_id,
        'shop_name': str(entry.get('shop_name') or '').strip(),
        'master_name': str(entry.get('master_name') or '').strip(),
        'source': src if src in VALID_SOURCES else SRC_MANUAL,
        'score': score,
        'audit': audit if audit in VALID_AUDIT else AUDIT_PENDING,
        'action': action if action in VALID_ACTIONS else ACTION_FOLLOW,
        'remark': str(entry.get('remark') or '').strip(),
        'updated_at': str(entry.get('updated_at') or '').strip(),
    }


def get_entries_for_spu(
    spu_id: str,
    mappings: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """取某 spuId 的全部映射（已 normalize）。"""
    if mappings is None:
        mappings = load_mappings()
    raw = mappings.get(str(spu_id or '').strip()) or []
    return [normalize_entry(x) for x in raw if isinstance(x, dict)]


def confirmed_entries(
    spu_id: str,
    mappings: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """只取**可自动执行**的映射：已确认 + 跟随主档。"""
    return [
        e
        for e in get_entries_for_spu(spu_id, mappings)
        if e['audit'] == AUDIT_CONFIRMED and e['action'] == ACTION_FOLLOW
    ]


def index_by_goods_key(
    mappings: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """建 ``店铺\\x00商品ID`` → 映射条目 的反向索引，便于去重与执行前查重。"""
    if mappings is None:
        mappings = load_mappings()
    out: Dict[str, Dict[str, Any]] = {}
    for spu_id, entries in mappings.items():
        for raw in entries:
            e = normalize_entry(raw)
            if not e['shop'] or not e['goods_id']:
                continue
            out[f"{e['shop']}\x00{e['goods_id']}"] = {**e, 'spu_id': spu_id}
    return out


def build_statistics(mappings: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """映射表的健康度统计，供诊断页/日志使用。"""
    if mappings is None:
        mappings = load_mappings()
    total_spu = len(mappings)
    total_entries = 0
    by_audit: Dict[str, int] = {}
    by_source: Dict[str, int] = {}
    by_shop: Dict[str, int] = {}
    for entries in mappings.values():
        for raw in entries:
            e = normalize_entry(raw)
            if not e['shop'] or not e['goods_id']:
                continue
            total_entries += 1
            by_audit[e['audit']] = by_audit.get(e['audit'], 0) + 1
            by_source[e['source']] = by_source.get(e['source'], 0) + 1
            by_shop[e['shop']] = by_shop.get(e['shop'], 0) + 1
    confirmed = by_audit.get(AUDIT_CONFIRMED, 0)
    return {
        'spu_count': total_spu,
        'entry_count': total_entries,
        'by_audit': by_audit,
        'by_source': by_source,
        'by_shop': dict(sorted(by_shop.items(), key=lambda x: -x[1])),
        'confirmed_count': confirmed,
        'confirmed_rate': round(confirmed / total_entries * 100, 1) if total_entries else 0.0,
    }


def merge_suggestions(
    existing: Dict[str, List[Dict[str, Any]]],
    suggestions: Iterable[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """把自动建议合并进现有映射，**不覆盖**已有的人工条目。

    ``suggestions`` 每项需含 ``spu_id / shop / goods_id``，可选其余字段。
    同一 ``店铺+商品ID`` 已存在时跳过，保证人工确认过的设置不被跑批覆盖。
    """
    out = {k: [normalize_entry(x) for x in v] for k, v in existing.items()}
    seen: Dict[str, set] = {}
    for spu, entries in out.items():
        seen[spu] = {f"{e['shop']}\x00{e['goods_id']}" for e in entries}

    added = 0
    for sug in suggestions:
        spu = str(sug.get('spu_id') or '').strip()
        if not spu:
            continue
        entry = normalize_entry(sug)
        if not entry['shop'] or not entry['goods_id']:
            continue
        key = f"{entry['shop']}\x00{entry['goods_id']}"
        bucket = seen.setdefault(spu, set())
        if key in bucket:
            continue
        out.setdefault(spu, []).append(entry)
        bucket.add(key)
        added += 1
    logger.info('合并映射建议: 新增 %d 条', added)
    return out


__all__ = [
    'ACTION_FOLLOW',
    'ACTION_NEVER',
    'AUDIT_CONFIRMED',
    'AUDIT_IGNORED',
    'AUDIT_PENDING',
    'MAPPING_FILE_REL',
    'SRC_AI',
    'SRC_EXACT',
    'SRC_MANUAL',
    'SRC_NORMALIZED',
    'VALID_ACTIONS',
    'VALID_AUDIT',
    'VALID_SOURCES',
    'build_statistics',
    'confirmed_entries',
    'get_entries_for_spu',
    'index_by_goods_key',
    'load_mappings',
    'merge_suggestions',
    'normalize_entry',
    'save_mappings',
]
