#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
商品映射覆盖率报告：飞书「库存主档」× 拼多多「店铺商品导出」对齐分析。

用途：在做库存同步（库存归零 → 店铺下架）之前，先量化两边的可对齐程度，
避免用低置信度匹配去驱动「下架」这类不可逆动作。

数据源：
  - 飞书主档：`lark-cli base +record-list`（默认，需先 `lark-cli auth login`）
  - 店铺商品：拼多多商家后台「商品管理 → 导出」的 xlsx（店铺名称/商品ID/商品名称/商品编码/销售状态）

用法::

    python scripts/goods_mapping_report.py --excel docs/拼多多商品数据/店铺商品导出122690021990.xlsx
    python scripts/goods_mapping_report.py --excel xxx.xlsx --feishu-json tmp_feishu.json
    python scripts/goods_mapping_report.py --excel xxx.xlsx --thresholds 0,3,5,10 --json

输出的关键结论：
  1. 每个店铺的商品能在主档找到多少（0% 的店铺说明该店未纳入主档覆盖）
  2. 名称归一后仍匹配不上的数量（说明是「不同商品」而非「命名差异」）
  3. 若按「库存 <= N 则下架」执行，会实际波及多少个在售店铺商品
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_BASE_TOKEN = 'MBcjbD0BhanE0EsQekzcGrjSnqb'
DEFAULT_TABLE_ID = 'tblDbMCafor8bGPW'
DEFAULT_APP_TOKEN = ''  # 与 base token 同名概念，lark-cli 用 --base-token

# 营销词/店铺前缀：归一化时剔除，避免「乐沙儿xxx」与「xxx」被误判为不同商品
NOISE_WORDS = (
    '乐沙儿', '嘟可爱', '代卖', '代购', '专柜', '正品', '现货', '秒发', '刮码', '国内',
    '包邮', '新款', '同款', '官方', '旗舰店', '旗舰', '授权', '直营',
    '送替换', '买一送一', '拍下立减', '限时', '特价', '清仓',
)


# ── 归一化 ────────────────────────────────────────────────
def nfkc(s: str) -> str:
    return unicodedata.normalize('NFKC', s or '')


def norm_name(s: str) -> str:
    """全半角归一 + 去空白 + 去标点 + 小写。最保守的归一，能对上说明确实是同一商品名。"""
    s = nfkc(s)
    s = re.sub(r'[\s\u3000]+', '', s)
    s = re.sub(r'[()【】\[\]<>《》「」"\'~\-—_/\\|,，。、:：;；!！?？*×+]', '', s)
    return s.lower()


def norm_name_stripped(s: str) -> str:
    """在 norm_name 基础上去掉营销前缀与【】内容，用于识别「同一商品不同话术」。"""
    s = nfkc(s)
    s = re.sub(r'【[^】]*】', '', s)
    s = re.sub(r'\([^)]*到期[^)]*\)', '', s)
    for w in NOISE_WORDS:
        s = s.replace(w, '')
    s = re.sub(r'[\s\u3000]+', '', s)
    s = re.sub(r'[()【】\[\]<>《》「」"\'~\-—_/\\|,，。、:：;；!！?？*×+]', '', s)
    return s.lower()


# ── 数据读取 ──────────────────────────────────────────────
def _resolve_cli(lark_cli: str) -> str:
    """Windows 下 `lark-cli` 实为 .cmd/.ps1，subprocess 不会自动补扩展名，需先解析。"""
    import shutil  # noqa: PLC0415

    if not lark_cli:
        return lark_cli
    p = Path(lark_cli)
    if p.is_file():
        return str(p)
    found = shutil.which(lark_cli)
    if found:
        return found
    for suffix in ('.cmd', '.exe', '.bat', '.ps1'):
        found = shutil.which(lark_cli + suffix)
        if found:
            return found
    return lark_cli


def load_feishu_via_cli(base_token: str, table_id: str, identity: str, lark_cli: str) -> List[Dict[str, Any]]:
    """分页拉取飞书表全部记录（200/页）。"""
    lark_cli = _resolve_cli(lark_cli)
    out: List[Dict[str, Any]] = []
    offset = 0
    while True:
        cmd = [
            lark_cli, 'base', '+record-list',
            '--base-token', base_token,
            '--table-id', table_id,
            '--limit', '200',
            '--offset', str(offset),
            '--format', 'json',
            '--as', identity,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f'lark-cli 失败 (exit {proc.returncode}): {proc.stderr or proc.stdout}')
        raw = (proc.stdout or '').strip()
        if not raw:
            break
        env = json.loads(raw)
        if not env.get('ok'):
            raise RuntimeError(f'lark-cli 返回 ok=false: {raw[:500]}')
        data = env.get('data') or {}
        fields = data.get('fields') or []
        rows = data.get('data') or []
        ids = data.get('record_id_list') or []
        for i, row in enumerate(rows):
            rec = {fields[j]: (row[j] if j < len(row) else None) for j in range(len(fields))}
            rec['_record_id'] = ids[i] if i < len(ids) else None
            out.append(rec)
        if not data.get('has_more') or not rows:
            break
        offset += len(rows)
    return out


def load_feishu_from_json(path: Path) -> List[Dict[str, Any]]:
    """读取 `lark-cli ... --format json` 的原始信封（支持单文件或数组）。"""
    blob = path.read_bytes()
    for enc in ('utf-8-sig', 'utf-16', 'gbk'):
        try:
            raw = blob.decode(enc).strip()
            break
        except UnicodeDecodeError:
            continue
    else:
        raise RuntimeError(f'无法解码 {path}')
    env = json.loads(raw)
    envelopes = env if isinstance(env, list) else [env]
    out: List[Dict[str, Any]] = []
    for e in envelopes:
        data = (e or {}).get('data') or {}
        fields = data.get('fields') or []
        ids = data.get('record_id_list') or []
        for i, row in enumerate(data.get('data') or []):
            rec = {fields[j]: (row[j] if j < len(row) else None) for j in range(len(fields))}
            rec['_record_id'] = ids[i] if i < len(ids) else None
            out.append(rec)
    return out


def load_excel(path: Path) -> List[Dict[str, Any]]:
    try:
        import openpyxl  # noqa: PLC0415
    except ImportError as e:  # pragma: no cover
        raise RuntimeError('需要 openpyxl：pip install openpyxl') from e
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    hdr = list(rows[0])
    return [dict(zip(hdr, r)) for r in rows[1:] if any(r)]


# ── 分析 ──────────────────────────────────────────────────
def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def build_report(
    feishu: List[Dict[str, Any]],
    excel: List[Dict[str, Any]],
    *,
    name_field: str = '商品名称',
    stock_field: str = '库存',
    shop_field: str = '店铺名称',
    thresholds: Tuple[float, ...] = (0, 3, 5, 10),
) -> Dict[str, Any]:
    valid_f = [r for r in feishu if str(r.get(name_field) or '').strip()]
    f_by_raw = {norm_name(str(r.get(name_field))): r for r in valid_f}
    f_by_strip = {norm_name_stripped(str(r.get(name_field))): r for r in valid_f}

    e_by_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    e_by_strip: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in excel:
        n = str(r.get(name_field) or '')
        if not n.strip():
            continue
        e_by_raw[norm_name(n)].append(r)
        e_by_strip[norm_name_stripped(n)].append(r)

    # 1) 名称对齐率
    raw_hit = len(set(f_by_raw) & set(e_by_raw))
    strip_hit = len(set(f_by_strip) & set(e_by_strip))

    # 2) 按店铺的命中率（判断哪些店铺已被主档覆盖）
    by_shop: Dict[str, Dict[str, Any]] = {}
    shops = defaultdict(list)
    for r in excel:
        shops[str(r.get(shop_field) or '').strip()].append(r)
    for shop, rows in shops.items():
        hit = sum(1 for r in rows if norm_name_stripped(str(r.get(name_field) or '')) in f_by_strip)
        by_shop[shop] = {
            'goods_count': len(rows),
            'matched': hit,
            'rate': round(hit / len(rows) * 100, 1) if rows else 0.0,
        }

    # 3) 阈值触发量（只在「能对上主档」的在售商品里统计，即当前可自动执行的量）
    threshold_rows = []
    for thr in thresholds:
        trigger_items, actionable, goods_cnt = 0, 0, 0
        for r in valid_f:
            stock = _num(r.get(stock_field))
            if stock is None or stock > thr:
                continue
            trigger_items += 1
            hits = e_by_strip.get(norm_name_stripped(str(r.get(name_field)))) or []
            hits = [h for h in hits if '在售' in str(h.get('销售状态') or '')]
            if hits:
                actionable += 1
                goods_cnt += len(hits)
        threshold_rows.append({
            'stock_lte': thr,
            'feishu_triggered': trigger_items,
            'with_on_sale_goods': actionable,
            'on_sale_goods': goods_cnt,
        })

    # 4) 反向校验：在售商品的库存是否 100% > 0（验证「库存=0 必不在售」的业务假设）
    zero_stock_on_sale = []
    stocks_on_sale: List[float] = []
    uncovered = 0
    for r in excel:
        master = f_by_strip.get(norm_name_stripped(str(r.get(name_field) or '')))
        if not master:
            uncovered += 1
            continue
        s = _num(master.get(stock_field))
        if s is None:
            continue
        stocks_on_sale.append(s)
        if s <= 0 and '在售' in str(r.get('销售状态') or ''):
            zero_stock_on_sale.append({
                'name': master.get(name_field),
                'shop': r.get(shop_field),
                'goods_id': r.get('商品ID'),
            })

    return {
        'feishu_rows': len(feishu),
        'feishu_valid_rows': len(valid_f),
        'excel_rows': len(excel),
        'excel_shops': len(shops),
        'match': {
            'raw_name_intersection': raw_hit,
            'stripped_name_intersection': strip_hit,
            'feishu_only': len(set(f_by_strip) - set(e_by_strip)),
            'excel_only': len(set(e_by_strip) - set(f_by_strip)),
            'feishu_coverage_pct': round(strip_hit / max(1, len(f_by_strip)) * 100, 1),
        },
        'by_shop': dict(sorted(by_shop.items(), key=lambda x: -x[1]['goods_count'])),
        'excel_uncovered_goods': uncovered,
        'thresholds': threshold_rows,
        'sanity_check': {
            'on_sale_with_master': len(stocks_on_sale),
            'zero_stock_but_on_sale': len(zero_stock_on_sale),
            'samples': zero_stock_on_sale[:10],
            'min_stock_on_sale': min(stocks_on_sale) if stocks_on_sale else None,
        },
    }


def print_report(rep: Dict[str, Any]) -> None:
    m = rep['match']
    print('=' * 68)
    print('商品映射覆盖率报告')
    print('=' * 68)
    print(f"飞书主档: {rep['feishu_rows']} 行（有效 {rep['feishu_valid_rows']}）")
    print(f"店铺商品: {rep['excel_rows']} 行 / {rep['excel_shops']} 个店铺")
    print()
    print('【名称对齐】')
    print(f"  原文精确相同      : {m['raw_name_intersection']}")
    print(f"  归一化后相同      : {m['stripped_name_intersection']}"
          f"  （占主档 {m['feishu_coverage_pct']}%）")
    print(f"  仅主档有          : {m['feishu_only']}")
    print(f"  仅店铺商品有      : {m['excel_only']}")
    print()
    print('【按店铺覆盖】— 命中率 0% 说明该店尚未纳入主档')
    print(f"  {'店铺':<16}{'商品数':>8}{'命中':>8}{'命中率':>10}")
    print('  ' + '-' * 44)
    for shop, d in rep['by_shop'].items():
        flag = '   ← 未覆盖' if d['matched'] == 0 and d['goods_count'] > 0 else ''
        print(f"  {shop:<16}{d['goods_count']:>8}{d['matched']:>8}{d['rate']:>9}%{flag}")
    print()
    print('【阈值触发模拟】— 「库存 <= N 则下架」实际会波及多少在售商品')
    print(f"  {'阈值':<10}{'主档触发款数':>14}{'有在售商品':>12}{'在售商品数':>12}")
    print('  ' + '-' * 48)
    for t in rep['thresholds']:
        print(f"  <= {t['stock_lte']:<7}{t['feishu_triggered']:>14}"
              f"{t['with_on_sale_goods']:>12}{t['on_sale_goods']:>12}")
    print()
    sc = rep['sanity_check']
    print('【业务假设校验】库存=0 应当不在售')
    print(f"  在售且有主档的商品      : {sc['on_sale_with_master']}")
    print(f"  主档库存<=0 却仍在售    : {sc['zero_stock_but_on_sale']}"
          f"{'  ✓ 假设成立' if sc['zero_stock_but_on_sale'] == 0 else '  ✗ 需排查'}")
    if sc['min_stock_on_sale'] is not None:
        print(f"  在售商品的最小主档库存  : {sc['min_stock_on_sale']:.0f}")
    print()
    print('【结论】')
    uncovered = rep['excel_uncovered_goods']
    if uncovered:
        print(f"  · {uncovered} 个店铺商品无主档对应 → 必须先建映射表，不能靠名称硬匹配")
    if m['feishu_coverage_pct'] < 80:
        print(f"  · 主档覆盖率仅 {m['feishu_coverage_pct']}% → 直接自动下架风险高，"
              '建议先「仅生成计划 + 人工确认」')
    print('  · 下架属不可逆动作：映射置信度不足时应进人工复核队列')


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description='飞书库存主档 × 店铺商品 映射覆盖率报告')
    p.add_argument('--excel', required=True, help='拼多多店铺商品导出 xlsx')
    p.add_argument('--feishu-json', help='已抓取的 lark-cli JSON（不传则实时调用 lark-cli）')
    p.add_argument('--base-token', default=DEFAULT_BASE_TOKEN)
    p.add_argument('--table-id', default=DEFAULT_TABLE_ID)
    p.add_argument('--as', dest='identity', default='user', choices=('user', 'bot'))
    p.add_argument('--lark-cli', default='lark-cli')
    p.add_argument('--thresholds', default='0,3,5,10', help='库存阈值，逗号分隔')
    p.add_argument('--json', action='store_true', help='输出 JSON')
    args = p.parse_args(argv)

    excel_path = Path(args.excel)
    if not excel_path.is_file():
        print(f'找不到 Excel: {excel_path}', file=sys.stderr)
        return 2

    try:
        if args.feishu_json:
            feishu = load_feishu_from_json(Path(args.feishu_json))
        else:
            feishu = load_feishu_via_cli(args.base_token, args.table_id, args.identity, args.lark_cli)
    except Exception as e:
        print(f'读取飞书主档失败: {e}', file=sys.stderr)
        print('提示：也可先用 lark-cli 导出 JSON，再通过 --feishu-json 传入', file=sys.stderr)
        return 1

    excel = load_excel(excel_path)
    thresholds = tuple(float(x) for x in args.thresholds.split(',') if x.strip())
    rep = build_report(feishu, excel, thresholds=thresholds)

    if args.json:
        json.dump(rep, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write('\n')
    else:
        print_report(rep)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
