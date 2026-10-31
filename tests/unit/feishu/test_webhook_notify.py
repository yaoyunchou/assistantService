"""feishu webhook notify 卡片构建单元测试。"""
from __future__ import annotations

import base64

from tools.feishu.webhook.notify import _decode_base64_image, build_sync_notification_card


_TINY_PNG_B64 = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg=='
)


def test_build_card_basic_structure():
    body = build_sync_notification_card(
        system_title='拼多多',
        description='同步完成',
        link_url='http://127.0.0.1:8099/tools/pinduoduo',
        link_text='打开助手',
    )
    assert body['msg_type'] == 'interactive'
    card = body['card']
    assert card['header']['title']['content'] == '拼多多'
    assert card['header']['template'] == 'blue'
    elements = card['elements']
    assert any(e.get('tag') == 'action' for e in elements)


def test_build_card_with_at_mentions():
    body = build_sync_notification_card(
        system_title='登录加急',
        description='请扫码',
        link_url='http://127.0.0.1:8099',
        urgent=True,
        card_type='login_urgent',
        header_template='red',
        at_open_ids=['ou_test123'],
    )
    md_content = body['card']['elements'][0]['text']['content']
    assert '<at id=ou_test123></at>' in md_content
    assert body['card']['header']['template'] == 'red'


def test_build_card_custom_bot_keyword():
    body = build_sync_notification_card(
        system_title='通知',
        description='正文',
        link_url='',
        custom_bot_keyword='如意助手',
    )
    title = body['card']['header']['title']['content']
    md = body['card']['elements'][0]['text']['content']
    assert '如意助手' in title
    assert '如意助手' in md


def test_decode_base64_image_data_url():
    raw, fname = _decode_base64_image(f'data:image/png;base64,{_TINY_PNG_B64}')
    assert len(raw) > 0
    assert fname == 'qrcode.png'


def test_decode_base64_image_plain():
    raw, fname = _decode_base64_image(_TINY_PNG_B64)
    assert len(raw) > 0
    assert fname == 'qrcode.png'
