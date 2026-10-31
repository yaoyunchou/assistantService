"""integrations.nest_client 单元测试。"""
from __future__ import annotations

from integrations.nest_client import extract_chat_text, resolve_nest_api_base


def test_extract_chat_text_from_data_content():
    text = extract_chat_text({'code': 200, 'data': {'content': '{"distancePx": 150}'}})
    assert '150' in text


def test_resolve_nest_api_base_default():
    base = resolve_nest_api_base()
    assert base.endswith('/xcx/api/v1')
