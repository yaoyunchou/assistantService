"""feishu contact_lookup 单元测试。"""
from __future__ import annotations

import os

import pytest

from tools.feishu.contact_lookup import (
    build_at_mentions_md,
    is_open_id,
    parse_mention_input,
)


def test_parse_mention_input_comma_separated():
    assert parse_mention_input('01848, 01999') == ['01848', '01999']


def test_parse_mention_input_empty():
    assert parse_mention_input('') == []
    assert parse_mention_input('   ') == []


def test_is_open_id():
    assert is_open_id('ou_abc123') is True
    assert is_open_id('on_abc123') is True
    assert is_open_id('01848') is False


def test_build_at_mentions_md():
    md = build_at_mentions_md(['ou_aaa', 'ou_bbb'])
    assert md == '<at id=ou_aaa></at> <at id=ou_bbb></at>'


def test_build_at_mentions_md_empty():
    assert build_at_mentions_md([]) == ''


def test_load_env_employee_map(monkeypatch):
    monkeypatch.setenv('FEISHU_EMPLOYEE_OPEN_ID_MAP', '01848:ou_map1,01999:ou_map2')
    monkeypatch.delenv('FEISHU_MY_EMPLOYEE_NO', raising=False)
    monkeypatch.delenv('FEISHU_USER_ID', raising=False)
    from tools.feishu.contact_lookup import _load_env_employee_map
    m = _load_env_employee_map()
    assert m['01848'] == 'ou_map1'
    assert m['01999'] == 'ou_map2'
