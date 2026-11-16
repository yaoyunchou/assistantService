"""拼多多商家后台账号登录：切到「账号登录」并提交，不启动浏览器。"""
from __future__ import annotations

import pytest

from spider.pinduoduo.client import PinduoduoClient


@pytest.fixture(autouse=True)
def _isolated_login_audit(tmp_path, monkeypatch):
    """每个用例用独立的审计文件，避免节流计数互相污染。"""
    audit = tmp_path / 'pdd_login_audit.jsonl'
    monkeypatch.setattr('spider.pinduoduo.client._login_audit._audit_path', lambda: audit)
    yield audit
    # tmp_path 会自动清理


class _Locator:
    def __init__(self, page, selector):
        self.page = page
        self.selector = selector

    def count(self):
        tab_sel = 'password_log' in self.selector or '账号登录' in self.selector
        if tab_sel and getattr(self.page, 'never_tab', False):
            return 0
        if tab_sel and not getattr(self.page, 'tab_ready', True):
            return 0
        return 1

    @property
    def first(self):
        return self

    def click(self):
        self.page.clicks.append(self.selector)

    def fill(self, value):
        self.page.filled[self.selector] = value


class _Page:
    def __init__(self, url, body='', leave_after_submit=True):
        self.url = url
        self.body = body
        self.leave_after_submit = leave_after_submit
        self.clicks = []
        self.filled = {}
        self.frames = []

    def locator(self, selector):
        return _Locator(self, selector)

    def wait_for_selector(self, selector, **kwargs):
        return None

    def wait_for_timeout(self, ms):
        if not getattr(self, 'never_tab', False):
            self.tab_ready = True
        if self.leave_after_submit and any('account_login_confirmation' in c for c in self.clicks):
            self.url = 'https://mms.pinduoduo.com/erp/order/audit'

    def evaluate(self, script):
        return self.body


def test_login_with_account_submits_env_credentials(monkeypatch):
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')
    page = _Page('https://mms.pinduoduo.com/login/')
    client = PinduoduoClient(page=page)

    result = client.login_with_account()

    assert result['ok'] is True
    assert page.filled['#usernameId'] == 'shop_user'
    assert page.filled['#passwordId'] == 'secret-pass'
    assert '[data-tracking-click-viewid="password_log"]' in page.clicks
    assert '[data-tracking-click-viewid="account_login_confirmation"]' in page.clicks


def test_login_with_account_skips_when_password_missing(monkeypatch):
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', '')
    client = PinduoduoClient(page=_Page('https://mms.pinduoduo.com/login/'))

    result = client.login_with_account()

    assert result['skipped'] is True
    assert result['ok'] is False


def test_login_with_account_reports_page_error_without_password(monkeypatch):
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')
    page = _Page(
        'https://mms.pinduoduo.com/login/',
        body='账号或密码不正确',
        leave_after_submit=False,
    )
    client = PinduoduoClient(page=page)

    result = client.login_with_account()

    assert result['ok'] is False
    assert '账号或密码' in result['error']
    assert 'secret-pass' not in result['error']


def test_login_with_account_waits_until_tab_appears(monkeypatch):
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')
    page = _Page('https://mms.pinduoduo.com/login/')
    page.tab_ready = False
    client = PinduoduoClient(page=page)

    result = client.login_with_account()

    assert result['ok'] is True
    assert '[data-tracking-click-viewid="password_log"]' in page.clicks


def test_login_with_account_reports_missing_tab_without_hanging(monkeypatch):
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')
    page = _Page('https://mms.pinduoduo.com/login/', body='页面加载中')
    page.never_tab = True
    client = PinduoduoClient(page=page)
    client._account_tab_timeout_ms = 0

    result = client.login_with_account()

    assert result['ok'] is False
    assert '账号登录' in result['error']
    assert 'secret-pass' not in result['error']


def test_login_with_account_throttled_after_daily_limit(monkeypatch):
    """同一天第二次密码登录应被节流，不再提交密码。"""
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PDD_ACCOUNT_LOGIN_MAX_PER_DAY', 1)
    monkeypatch.setattr('spider.pinduoduo.client.Config.PDD_ACCOUNT_LOGIN_MIN_GAP_SECONDS', 0)

    # 第一次：正常提交并成功
    page1 = _Page('https://mms.pinduoduo.com/login/')
    r1 = PinduoduoClient(page=page1).login_with_account()
    assert r1['ok'] is True

    # 第二次：应被拦下，页面一次都不点
    page2 = _Page('https://mms.pinduoduo.com/login/')
    r2 = PinduoduoClient(page=page2).login_with_account()

    assert r2['ok'] is False
    assert r2.get('throttled') is True
    assert '上限' in r2['error']
    assert page2.clicks == []          # 没有点击任何元素
    assert page2.filled == {}          # 没有填写账号密码


def test_login_with_account_throttled_by_min_gap(monkeypatch):
    """两次登录间隔不足时应被节流。"""
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PDD_ACCOUNT_LOGIN_MAX_PER_DAY', 0)  # 不限次数
    monkeypatch.setattr('spider.pinduoduo.client.Config.PDD_ACCOUNT_LOGIN_MIN_GAP_SECONDS', 21600)

    page1 = _Page('https://mms.pinduoduo.com/login/')
    assert PinduoduoClient(page=page1).login_with_account()['ok'] is True

    page2 = _Page('https://mms.pinduoduo.com/login/')
    r2 = PinduoduoClient(page=page2).login_with_account()

    assert r2['ok'] is False
    assert r2.get('throttled') is True
    assert '间隔' in r2['error']
    assert page2.clicks == []


def test_login_audit_records_attempt_and_success(monkeypatch, _isolated_login_audit):
    """审计文件应记录 attempt 与 success，且不含明文密码。"""
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_USERNAME', 'shop_user')
    monkeypatch.setattr('spider.pinduoduo.client.Config.PINDUODUO_PASSWORD', 'secret-pass')

    page = _Page('https://mms.pinduoduo.com/login/')
    assert PinduoduoClient(page=page).login_with_account()['ok'] is True

    text = _isolated_login_audit.read_text(encoding='utf-8')
    assert 'password_login_attempt' in text
    assert 'password_login_success' in text
    assert 'secret-pass' not in text       # 密码绝不落盘
    assert 'shop_user' in text             # 账号可记录，便于审计
