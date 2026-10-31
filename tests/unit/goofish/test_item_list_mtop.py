"""闲鱼 mtop 响应解析单元测试（无浏览器）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from spider.goofish.item_list import extract_items_from_payload

_FIXTURE = (
    Path(__file__).resolve().parents[3]
    / 'src'
    / 'spider'
    / 'goofish'
    / 'scripts'
    / 'fixtures'
    / 'item-list-mtop.json'
)


@pytest.fixture(scope='module')
def parsed_items():
    payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
    items = extract_items_from_payload(payload)
    return items, {item['itemId']: item for item in items}


def test_finds_all_items(parsed_items):
    items, _ = parsed_items
    assert len(items) == 3


def test_maps_alternate_id_keys(parsed_items):
    _, by_id = parsed_items
    assert set(by_id.keys()) == {'801000000001', '801000000002', '801000000003'}


def test_maps_alternate_title_keys(parsed_items):
    _, by_id = parsed_items
    assert by_id['801000000001']['title'] == '全新未拆封 机械键盘 87键'
    assert by_id['801000000002']['title'] == '二手 显示器 27寸 2K'
    assert by_id['801000000003']['title'] == '闲置 平板电脑 保护套'


def test_maps_alternate_price_keys(parsed_items):
    _, by_id = parsed_items
    assert by_id['801000000001']['price'] == 299.0
    assert by_id['801000000002']['price'] == 1088.50
    assert by_id['801000000003']['price'] == 45.0


def test_normalizes_status(parsed_items):
    _, by_id = parsed_items
    assert by_id['801000000001']['status'] == 'online'
    assert by_id['801000000002']['status'] == 'offline'
    assert by_id['801000000003']['status'] == 'sold'


def test_completes_protocol_relative_urls(parsed_items):
    _, by_id = parsed_items
    assert by_id['801000000001']['coverUrl'].startswith('https://')
    assert by_id['801000000003']['coverUrl'].startswith('https://')


def test_builds_item_url_when_absent(parsed_items):
    items, _ = parsed_items
    for item in items:
        assert item['itemId'] in item['itemUrl']


def test_ignores_non_item_arrays():
    noise = {'ret': ['SUCCESS'], 'data': {'tabs': [{'name': '在售'}, {'name': '已下架'}]}}
    assert extract_items_from_payload(noise) == []
