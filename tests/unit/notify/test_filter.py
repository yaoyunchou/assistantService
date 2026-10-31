"""notify.filter 单元测试。"""
from __future__ import annotations

from unittest.mock import patch

from notify.event import NotifyEvent, NotifyLevel
from notify.filter import should_notify


def _event(level=NotifyLevel.INFO, **kwargs):
    defaults = {
        'source': 'scheduler',
        'level': level,
        'title': '任务完成',
        'description': '同步成功',
    }
    defaults.update(kwargs)
    return NotifyEvent(**defaults)


def test_error_level_always_notifies():
    assert should_notify(_event(NotifyLevel.ERROR)) is True


def test_urgent_level_always_notifies():
    assert should_notify(_event(NotifyLevel.URGENT)) is True


def test_login_qr_extra_always_notifies():
    ev = _event(NotifyLevel.INFO, extra={'kind': 'login_qr'})
    assert should_notify(ev) is True


@patch('notify.filter._ai_should_notify', return_value=False)
def test_info_level_uses_ai_filter(mock_ai):
    assert should_notify(_event(NotifyLevel.INFO)) is False
    mock_ai.assert_called_once()


@patch('notify.filter._ai_should_notify', side_effect=RuntimeError('network'))
def test_ai_failure_falls_back_to_send(_mock_ai):
    assert should_notify(_event(NotifyLevel.WARNING)) is True
