"""拼多多待发货虚拟列表脚本集成测试（Playwright + fixture）。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_PDD = _REPO / 'src' / 'spider' / 'pinduoduo'
_SCRIPT = _PDD / 'scripts' / 'pdd-erp-order-delivering-list-query.js'
_FIXTURE = _PDD / 'scripts' / 'fixtures' / 'delivering-virtual-list.html'
_TOTAL = 50

_EVAL = """
async (args) => {
  delete window.__PDD_ERP_DELIVERING_LIST_AUTO_SCROLL;
  delete window.__PDD_ERP_DELIVERING_LIST_SCROLL_MAX_STEPS;
  delete window.__PDD_ERP_DELIVERING_LIST_SCROLL_PAUSE_MS;
  delete window.__PDD_ERP_DELIVERING_LIST_RESTORE_SCROLL;
  delete window.__PDD_ERP_DELIVERING_LIST_MIN_WAIT_MS;
  delete window.__PDD_ERP_DELIVERING_LIST_MAX_WAIT_MS;
  if (args.autoScroll !== undefined) {
    window.__PDD_ERP_DELIVERING_LIST_AUTO_SCROLL = args.autoScroll;
  }
  if (args.scrollMaxSteps != null) {
    window.__PDD_ERP_DELIVERING_LIST_SCROLL_MAX_STEPS = Number(args.scrollMaxSteps);
  }
  if (args.scrollPauseMs != null) {
    window.__PDD_ERP_DELIVERING_LIST_SCROLL_PAUSE_MS = Number(args.scrollPauseMs);
  }
  if (args.minWaitMs != null) {
    window.__PDD_ERP_DELIVERING_LIST_MIN_WAIT_MS = Number(args.minWaitMs);
  }
  if (args.maxWaitMs != null) {
    window.__PDD_ERP_DELIVERING_LIST_MAX_WAIT_MS = Number(args.maxWaitMs);
  }
  const source = args.source;
  const run = new Function('return ' + source);
  return await run();
}
"""

pytestmark = pytest.mark.playwright


def _load_script_source(path: Path) -> str:
    raw = path.read_text(encoding='utf-8').lstrip('\ufeff')
    return re.sub(r'^/\*[\s\S]*?\*/\s*', '', raw, count=1).strip()


def _run_script(script_source: str, *, auto_scroll: bool) -> dict:
    sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
    fixture_url = _FIXTURE.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(fixture_url, wait_until='domcontentloaded')
            page.wait_for_selector('tr[data-testid="beast-core-table-body-tr"]', timeout=5000)
            visible = page.evaluate('() => window.__FIXTURE_VISIBLE')
            total = page.evaluate('() => window.__FIXTURE_TOTAL')
            assert total == _TOTAL
            assert visible < _TOTAL
            raw = page.evaluate(
                _EVAL,
                {
                    'source': script_source,
                    'autoScroll': auto_scroll,
                    'scrollPauseMs': 40,
                    'scrollMaxSteps': 80,
                    'minWaitMs': 0,
                    'maxWaitMs': 800,
                },
            )
            assert isinstance(raw, dict)
            return raw
        finally:
            browser.close()


@pytest.fixture(scope='module')
def script_source():
    return _load_script_source(_SCRIPT)


def test_static_mode_only_viewport_incomplete(script_source):
    raw = _run_script(script_source, auto_scroll=False)
    assert raw.get('ok')
    rows = raw.get('rows') or []
    assert len(rows) < _TOTAL
    assert len(rows) >= 1


def test_scroll_mode_collects_all_50(script_source):
    raw = _run_script(script_source, auto_scroll=True)
    assert raw.get('ok'), raw.get('log')
    rows = raw.get('rows') or []
    order_nos = [r.get('orderNo') for r in rows if isinstance(r, dict)]
    assert len(rows) == _TOTAL
    assert len(set(order_nos)) == _TOTAL
    sample = rows[0]
    assert str(sample.get('orderNo', '')).startswith('260715')
    goods = sample.get('goods') or []
    assert len(goods) >= 1
    assert '测试商品' in (goods[0].get('title') or '')
