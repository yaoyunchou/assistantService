"""飞书通讯录：工号 / user_id / open_id 解析为 Webhook @ 提及目标。"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import requests

from tools.feishu.feishu_client import FeishuClient
from utils.logger import get_logger

logger = get_logger('FeishuContactLookup')

_DIRECTORY_FILTER_URL = 'https://open.feishu.cn/open-apis/directory/v1/employees/filter'
_FIND_BY_DEPT_URL = 'https://open.feishu.cn/open-apis/contact/v3/users/find_by_department'
_CONTACT_USER_URL = 'https://open.feishu.cn/open-apis/contact/v3/users'


@dataclass
class MentionTarget:
    """@ 提及解析结果。"""
    identifier: str
    open_id: str
    name: str = ''
    employee_no: str = ''


def parse_mention_input(raw: str) -> List[str]:
    """解析逗号 / 空格分隔的工号或 open_id。"""
    if not raw or not str(raw).strip():
        return []
    parts = re.split(r'[,，\s]+', str(raw).strip())
    return [p.strip() for p in parts if p.strip()]


def is_open_id(value: str) -> bool:
    s = (value or '').strip()
    return s.startswith('ou_') or s.startswith('on_')


def build_at_mentions_md(open_ids: Sequence[str]) -> str:
    """生成飞书 lark_md @ 标签（用于 Webhook 群卡片）。"""
    ids = [oid.strip() for oid in open_ids if oid and str(oid).strip()]
    if not ids:
        return ''
    return ' '.join(f'<at id={oid}></at>' for oid in ids)


def _load_env_employee_map() -> dict[str, str]:
    """从环境变量读取工号/user_id → open_id 映射。"""
    mapping: dict[str, str] = {}
    raw = (os.getenv('FEISHU_EMPLOYEE_OPEN_ID_MAP') or '').strip()
    for part in raw.split(','):
        if ':' not in part:
            continue
        key, val = part.split(':', 1)
        key, val = key.strip(), val.strip()
        if key and val:
            mapping[key] = val
    my_no = (os.getenv('FEISHU_MY_EMPLOYEE_NO') or '').strip()
    my_oid = (os.getenv('FEISHU_USER_ID') or '').strip()
    if my_no and my_oid.startswith('ou_'):
        for v in _employee_no_variants(my_no):
            mapping.setdefault(v, my_oid)
    return mapping


def _lookup_via_contact_user_id(
    client: FeishuClient,
    identifiers: Sequence[str],
) -> dict[str, MentionTarget]:
    """
    通过 contact/v3/users/{user_id} 查询（部分企业工号即 user_id，如 01848）。
    """
    token = client.get_tenant_access_token()
    if not token:
        return {}

    headers = {'Authorization': f'Bearer {token}'}
    found: dict[str, MentionTarget] = {}

    for ident in identifiers:
        for variant in _employee_no_variants(ident):
            if variant in found:
                continue
            try:
                r = requests.get(
                    f'{_CONTACT_USER_URL}/{variant}',
                    params={'user_id_type': 'user_id'},
                    headers=headers,
                    timeout=15,
                )
                body = r.json()
                if body.get('code') != 0:
                    continue
                user = (body.get('data') or {}).get('user') or {}
                open_id = (user.get('open_id') or '').strip()
                if not open_id:
                    continue
                emp_no = (user.get('employee_no') or '').strip()
                found[ident] = MentionTarget(
                    identifier=ident,
                    open_id=open_id,
                    name=(user.get('name') or '').strip(),
                    employee_no=emp_no or variant,
                )
                break
            except Exception as ex:
                logger.debug('contact user_id 查询 %s 失败: %s', variant, ex)
    return found


def _lookup_via_env_map(identifiers: Sequence[str]) -> dict[str, MentionTarget]:
    mapping = _load_env_employee_map()
    found: dict[str, MentionTarget] = {}
    for ident in identifiers:
        for variant in _employee_no_variants(ident):
            open_id = mapping.get(variant)
            if open_id and open_id.startswith('ou_'):
                found[ident] = MentionTarget(
                    identifier=ident,
                    open_id=open_id,
                    employee_no=variant,
                )
                break
    return found


def _employee_no_variants(employee_no: str) -> List[str]:
    """工号可能有前导零差异，生成待查询变体。"""
    s = (employee_no or '').strip()
    if not s:
        return []
    variants = [s]
    stripped = s.lstrip('0')
    if stripped and stripped != s:
        variants.append(stripped)
    if stripped:
        variants.append(stripped.zfill(5))
    # 去重保序
    seen: set[str] = set()
    out: List[str] = []
    for v in variants:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def _lookup_via_directory(
    client: FeishuClient,
    employee_nos: Sequence[str],
) -> dict[str, MentionTarget]:
    """通过 directory filter 按工号批量查询，返回 {原始工号: MentionTarget}。"""
    token = client.get_tenant_access_token()
    if not token:
        return {}

    # 收集所有变体，建立变体 -> 原始输入 的映射
    variant_to_original: dict[str, str] = {}
    all_variants: List[str] = []
    for no in employee_nos:
        for v in _employee_no_variants(no):
            variant_to_original[v] = no
            all_variants.append(v)

    if not all_variants:
        return {}

    try:
        payload = {
            'filter': {
                'conditions': [
                    {
                        'field': 'work_info.job_number',
                        'operator': 'in',
                        'value': json.dumps(all_variants, ensure_ascii=False),
                    }
                ]
            },
            'required_fields': [
                'base_info.name',
                'work_info.job_number',
            ],
            'page_request': {
                'page_size': min(len(all_variants) + 5, 100),
                'page_token': '',
            },
        }
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json; charset=utf-8',
        }
        params = {'employee_id_type': 'open_id'}
        r = requests.post(
            _DIRECTORY_FILTER_URL,
            params=params,
            json=payload,
            headers=headers,
            timeout=15,
        )
        body = r.json()
        if body.get('code') != 0:
            logger.debug('directory filter 查询工号失败: %s', body.get('msg'))
            return {}

        found: dict[str, MentionTarget] = {}
        for item in (body.get('data') or {}).get('employees') or []:
            base = item.get('base_info') or {}
            open_id = (
                (item.get('employee_id') or base.get('employee_id') or '').strip()
            )
            if not open_id:
                continue
            work = item.get('work_info') or {}
            job_no = (work.get('job_number') or '').strip()
            name_block = (base.get('name') or {}).get('name') or {}
            name = (name_block.get('default_value') or '').strip()
            if not name and isinstance(name_block.get('i18n_value'), dict):
                name = next(iter(name_block['i18n_value'].values()), '')
            original = variant_to_original.get(job_no)
            if original and original not in found:
                found[original] = MentionTarget(
                    identifier=original,
                    open_id=open_id,
                    name=str(name).strip(),
                    employee_no=job_no,
                )
        return found
    except Exception as ex:
        logger.warning('directory filter 查询异常: %s', ex)
        return {}


def _lookup_via_contact_departments(
    client: FeishuClient,
    employee_nos: Sequence[str],
) -> dict[str, MentionTarget]:
    """回退：遍历根部门用户列表，按 employee_no 匹配。"""
    token = client.get_tenant_access_token()
    if not token:
        return {}

    wanted = {no.strip() for no in employee_nos if no and str(no).strip()}
    if not wanted:
        return {}

    wanted_variants: set[str] = set()
    for no in wanted:
        wanted_variants.update(_employee_no_variants(no))

    found: dict[str, MentionTarget] = {}
    page_token: Optional[str] = None

    try:
        while True:
            params: dict = {
                'department_id': '0',
                'department_id_type': 'department_id',
                'page_size': 50,
                'user_id_type': 'open_id',
            }
            if page_token:
                params['page_token'] = page_token

            headers = {'Authorization': f'Bearer {token}'}
            r = requests.get(_FIND_BY_DEPT_URL, params=params, headers=headers, timeout=15)
            body = r.json()
            if body.get('code') != 0:
                logger.debug('find_by_department 失败: %s', body.get('msg'))
                break

            data = body.get('data') or {}
            for user in data.get('items') or []:
                emp_no = (user.get('employee_no') or '').strip()
                if not emp_no or emp_no not in wanted_variants:
                    continue
                open_id = (user.get('open_id') or '').strip()
                if not open_id:
                    continue
                # 映射回用户输入的工号
                for original in wanted:
                    if emp_no in _employee_no_variants(original) and original not in found:
                        found[original] = MentionTarget(
                            identifier=original,
                            open_id=open_id,
                            name=(user.get('name') or '').strip(),
                            employee_no=emp_no,
                        )

            if len(found) >= len(wanted):
                break
            page_token = data.get('page_token')
            if not page_token or not data.get('has_more'):
                break
    except Exception as ex:
        logger.warning('find_by_department 遍历异常: %s', ex)

    return found


def resolve_mention_targets(
    identifiers: Sequence[str],
    client: Optional[FeishuClient] = None,
) -> Tuple[List[MentionTarget], List[str]]:
    """
    将工号或 open_id 列表解析为 MentionTarget。

    Returns:
        (已解析列表, 未解析的原始标识列表)
    """
    if not identifiers:
        return [], []

    feishu = client or FeishuClient()
    resolved: List[MentionTarget] = []
    employee_nos: List[str] = []

    for raw in identifiers:
        s = (raw or '').strip()
        if not s:
            continue
        if is_open_id(s):
            resolved.append(MentionTarget(identifier=s, open_id=s))
        else:
            employee_nos.append(s)

    if not employee_nos:
        return resolved, []

    found: dict[str, MentionTarget] = {}

    # 1) contact user_id（部分企业工号即 user_id）
    found.update(_lookup_via_contact_user_id(feishu, employee_nos))

    missing = [no for no in employee_nos if no not in found]
    if missing:
        found.update(_lookup_via_env_map(missing))
        missing = [no for no in employee_nos if no not in found]

    if missing:
        found.update(_lookup_via_directory(feishu, missing))
        missing = [no for no in employee_nos if no not in found]

    if missing:
        found.update(_lookup_via_contact_departments(feishu, missing))

    for no in employee_nos:
        if no in found:
            resolved.append(found[no])

    unresolved = [no for no in employee_nos if no not in found]
    return resolved, unresolved


def resolve_open_ids(
    identifiers: Sequence[str],
    client: Optional[FeishuClient] = None,
) -> Tuple[List[str], List[str]]:
    """仅返回 open_id 列表与未解析标识。"""
    targets, unresolved = resolve_mention_targets(identifiers, client=client)
    return [t.open_id for t in targets], unresolved
