"""ai 模块在线集成测试（需 BANANA_AI_AK + 网络）。"""
from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.online

_TINY_RED_PNG_B64 = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg=='
)


def _ak_configured() -> bool:
    try:
        from config import Config
        return bool((getattr(Config, 'BANANA_AI_AK', '') or '').strip())
    except Exception:
        return bool((os.getenv('BANANA_AI_AK') or '').strip())


@pytest.fixture(autouse=True)
def _require_ak():
    if not _ak_configured():
        pytest.skip('BANANA_AI_AK 未配置，跳过在线测试')


def test_ask_text():
    from ai import ask
    reply = ask('请只回复两个字：你好', max_tokens=20)
    assert isinstance(reply, str)
    assert len(reply) > 0


def test_ask_stream():
    from ai import ask_stream
    chunks = list(ask_stream('请只回复两个字：测试', max_tokens=20))
    assert len(chunks) > 0
    assert len(''.join(chunks)) > 0


def test_ask_vision_local_bytes():
    from ai import ask_vision
    raw = base64.b64decode(_TINY_RED_PNG_B64)
    reply = ask_vision('这张图片的主色调是什么？用中文一句话回答', raw, max_tokens=50)
    assert isinstance(reply, str)
    assert len(reply) > 0


def test_ak_not_leaked_in_error():
    from ai import ask
    from config import Config
    ak = (getattr(Config, 'BANANA_AI_AK', '') or '').strip()
    reply = ask('请回复：OK', max_tokens=10)
    assert ak not in reply
