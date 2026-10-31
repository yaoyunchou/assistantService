"""notify.dedup 单元测试。"""
from __future__ import annotations

import time

import pytest

from notify.dedup import reset_for_tests, should_send_login_qr_webhook


@pytest.fixture(autouse=True)
def _clear_dedup():
    reset_for_tests()
    yield
    reset_for_tests()


def test_first_send_allowed(monkeypatch):
    monkeypatch.setattr('notify.dedup._cooldown_sec', lambda: 60)
    assert should_send_login_qr_webhook('pinduoduo') is True


def test_duplicate_blocked_within_cooldown(monkeypatch):
    monkeypatch.setattr('notify.dedup._cooldown_sec', lambda: 60)
    assert should_send_login_qr_webhook('pinduoduo') is True
    assert should_send_login_qr_webhook('pinduoduo') is False


def test_force_bypasses_cooldown(monkeypatch):
    monkeypatch.setattr('notify.dedup._cooldown_sec', lambda: 60)
    assert should_send_login_qr_webhook('pinduoduo') is True
    assert should_send_login_qr_webhook('pinduoduo', force=True) is True


def test_different_sources_isolated(monkeypatch):
    monkeypatch.setattr('notify.dedup._cooldown_sec', lambda: 60)
    assert should_send_login_qr_webhook('pinduoduo') is True
    assert should_send_login_qr_webhook('goofish') is True
    assert should_send_login_qr_webhook('pinduoduo') is False


def test_zero_cooldown_always_allows(monkeypatch):
    monkeypatch.setattr('notify.dedup._cooldown_sec', lambda: 0)
    assert should_send_login_qr_webhook('pinduoduo') is True
    assert should_send_login_qr_webhook('pinduoduo') is True


def test_source_normalized_case(monkeypatch):
    monkeypatch.setattr('notify.dedup._cooldown_sec', lambda: 60)
    assert should_send_login_qr_webhook('Pinduoduo') is True
    assert should_send_login_qr_webhook('pinduoduo') is False
