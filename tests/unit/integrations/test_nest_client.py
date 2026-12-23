"""integrations.nest_client 单元测试。"""
from __future__ import annotations

from integrations.nest_client import extract_chat_text, normalize_nest_api_base, resolve_nest_api_base


def test_extract_chat_text_from_data_content():
    text = extract_chat_text({'code': 200, 'data': {'content': '{"distancePx": 150}'}})
    assert '150' in text


def test_resolve_nest_api_base_default():
    base = resolve_nest_api_base()
    assert base.endswith('/xcx/api/v1') or base.endswith('/api/v1')


def test_normalize_nest_api_base_accepts_host_or_full_path():
    assert normalize_nest_api_base('https://nestapi.xfysj.top') == (
        'https://nestapi.xfysj.top/xcx/api/v1'
    )
    assert normalize_nest_api_base('https://nestapi.xfysj.top/xcx/api/v1') == (
        'https://nestapi.xfysj.top/xcx/api/v1'
    )
    assert normalize_nest_api_base('http://localhost:8080/api/v1') == (
        'http://localhost:8080/api/v1'
    )
