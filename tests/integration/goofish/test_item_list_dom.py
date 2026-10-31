"""闲鱼 DOM 兜底脚本集成测试（Playwright + fixture HTML）。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_GOOFISH = _REPO / 'src' / 'spider' / 'goofish'
_FIXTURE_HTML = _GOOFISH / 'scripts' / 'fixtures' / 'item-list.html'
_DOM_SCRIPT = _GOOFISH / 'scripts' / 'goofish-item-list.js'

_EVAL_DOM = """
async (args) => {
  window.__GOOFISH_ITEM_LIST_MAX_SCROLL = 1;
  window.__GOOFISH_ITEM_LIST_SCROLL_PAUSE = 10;
  const run = new Function('return ' + args.source);
  return await run();
}
"""

pytestmark = pytest.mark.playwright


@pytest.fixture(scope='module')
def dom_parse_result():
    playwright = pytest.importorskip('playwright.sync_api').sync_playwright
    source = _DOM_SCRIPT.read_text(encoding='utf-8').lstrip('\ufeff')
    source = re.sub(r'^/\*[\s\S]*?\*/\s*', '', source, count=1).strip()

    from utils.browser_path import find_chrome_executable
    chrome = find_chrome_executable()

    with playwright() as p:
        launch_kwargs = {'headless': True}
        if chrome:
            launch_kwargs['executable_path'] = chrome
        try:
            browser = p.chromium.launch(**launch_kwargs)
        except Exception as exc:
            pytest.skip(f'无法启动 Chromium: {exc}')
        try:
            page = browser.new_page()
            page.goto(_FIXTURE_HTML.resolve().as_uri())
            result = page.evaluate(_EVAL_DOM, {'source': source})
            items = result.get('items') or []
            yield result, {item['itemId']: item for item in items}
        finally:
            browser.close()


def test_script_succeeds(dom_parse_result):
    result, _ = dom_parse_result
    assert result.get('success'), f"脚本未成功: {result.get('log')}"


def test_finds_only_real_items(dom_parse_result):
    _, by_id = dom_parse_result
    assert len(by_id) == 3


def test_parses_price_and_status(dom_parse_result):
    _, by_id = dom_parse_result
    assert by_id['801000000001']['price'] == 299
    assert by_id['801000000001']['status'] == 'online'
    assert by_id['801000000002']['status'] == 'offline'
    assert by_id['801000000003']['status'] == 'sold'


def test_parses_title_and_cover(dom_parse_result):
    _, by_id = dom_parse_result
    assert by_id['801000000001']['title'] == '全新未拆封 机械键盘 87键'
    assert 'cover-a.jpg' in by_id['801000000001']['coverUrl']
