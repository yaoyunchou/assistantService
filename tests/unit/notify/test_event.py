"""notify.event 单元测试。"""
from __future__ import annotations

from notify.event import NotifyChannel, NotifyEvent, NotifyLevel


def test_defaults():
    ev = NotifyEvent(source='pinduoduo', level=NotifyLevel.WARNING, title='登录失效')
    assert ev.channel == NotifyChannel.FEISHU_WEBHOOK
    assert ev.description == ''
    assert ev.extra == {}
    assert ev.link_text == '查看详情'


def test_extra_at_open_ids():
    ev = NotifyEvent(
        source='pinduoduo',
        level=NotifyLevel.URGENT,
        title='需扫码',
        extra={'kind': 'login_qr', 'at_open_ids': ['ou_abc123']},
    )
    assert ev.extra['at_open_ids'] == ['ou_abc123']


def test_level_enum_values():
    assert NotifyLevel.URGENT.value == 'urgent'
    assert NotifyChannel.FEISHU_DM.value == 'feishu_dm'
