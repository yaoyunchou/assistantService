"""ai.banana_client 离线单元测试（无网络）。"""
from __future__ import annotations

import base64
import tempfile
from pathlib import Path

import pytest

_TINY_RED_PNG_B64 = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg=='
)


class TestExtractText:
    def test_plain_result(self):
        from ai.banana_client import _extract_text
        assert _extract_text({'success': True, 'result': 'hello'}) == 'hello'

    def test_string_top(self):
        from ai.banana_client import _extract_text
        assert _extract_text('直接是字符串') == '直接是字符串'

    def test_data_string(self):
        from ai.banana_client import _extract_text
        assert _extract_text({'success': True, 'data': 'world'}) == 'world'

    def test_data_nested_object(self):
        from ai.banana_client import _extract_text
        assert _extract_text({'success': True, 'data': {'content': 'nested'}}) == 'nested'

    def test_openai_choices_fallback(self):
        from ai.banana_client import _extract_text
        payload = {'choices': [{'message': {'content': 'openai-style'}}]}
        assert _extract_text(payload) == 'openai-style'

    def test_success_false_raises(self):
        from ai.banana_client import _extract_text
        with pytest.raises(RuntimeError, match='鉴权失败'):
            _extract_text({'success': False, 'error': '鉴权失败'})

    def test_empty_payload_returns_empty(self):
        from ai.banana_client import _extract_text
        assert _extract_text({'success': True, 'unrelated': 'x'}) == ''

    def test_field_priority_result_over_message(self):
        from ai.banana_client import _extract_text
        payload = {'success': True, 'result': '优先取这个', 'message': '不取这个'}
        assert _extract_text(payload) == '优先取这个'


class TestBananaAskMocked:
    def test_raises_on_empty_response(self):
        from ai import banana_client
        from ai.banana_client import banana_ask

        original_ak = banana_client._resolve_ak
        original_post = banana_client._http_post_json
        banana_client._resolve_ak = lambda: 'ak_fake_test'
        banana_client._http_post_json = lambda url, body, *, headers, timeout: {'success': True, 'unrelated': 'x'}
        try:
            with pytest.raises(RuntimeError, match='无文本内容'):
                banana_ask('hi', timeout=5)
        finally:
            banana_client._resolve_ak = original_ak
            banana_client._http_post_json = original_post

    def test_success_false_raises(self):
        from ai import banana_client
        from ai.banana_client import banana_ask

        original_ak = banana_client._resolve_ak
        original_post = banana_client._http_post_json
        banana_client._resolve_ak = lambda: 'ak_fake_test'
        banana_client._http_post_json = lambda url, body, *, headers, timeout: {'success': False, 'error': '鉴权失败'}
        try:
            with pytest.raises(RuntimeError, match='鉴权失败'):
                banana_ask('hi', timeout=5)
        finally:
            banana_client._resolve_ak = original_ak
            banana_client._http_post_json = original_post

    def test_builds_body_with_images(self):
        from ai import banana_client
        from ai.banana_client import banana_ask

        captured = {}
        original_ak = banana_client._resolve_ak
        original_post = banana_client._http_post_json
        banana_client._resolve_ak = lambda: 'ak_fake_test'

        def _capture(url, body, *, headers, timeout):
            captured['body'] = body
            captured['headers'] = headers
            return {'success': True, 'result': 'ok'}

        banana_client._http_post_json = _capture
        try:
            raw = base64.b64decode(_TINY_RED_PNG_B64)
            banana_ask('描述图片', system='你是助手', images=[raw], timeout=5)
            assert captured['body']['prompt'] == '描述图片'
            assert captured['body']['system'] == '你是助手'
            assert len(captured['body']['images']) == 1
            assert captured['body']['images'][0]['dataUrl'].startswith('data:image/png;base64,')
            assert captured['headers']['Authorization'] == 'Bearer ak_fake_test'
        finally:
            banana_client._resolve_ak = original_ak
            banana_client._http_post_json = original_post


class TestImageToDataUrl:
    def test_bytes_to_data_url(self):
        from ai.banana_client import _image_to_data_url
        raw = base64.b64decode(_TINY_RED_PNG_B64)
        url = _image_to_data_url(raw)
        assert url.startswith('data:image/png;base64,')
        assert _TINY_RED_PNG_B64 in url

    def test_remote_url_passthrough(self):
        from ai.banana_client import _image_to_data_url
        assert _image_to_data_url('https://example.com/a.jpg') == 'https://example.com/a.jpg'

    def test_data_url_passthrough(self):
        from ai.banana_client import _image_to_data_url
        src = 'data:image/png;base64,xxxx'
        assert _image_to_data_url(src) == src

    def test_local_file_png(self):
        from ai.banana_client import _image_to_data_url
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'shot.png'
            p.write_bytes(base64.b64decode(_TINY_RED_PNG_B64))
            assert _image_to_data_url(p).startswith('data:image/png;base64,')


class TestConfigResolve:
    def test_default_api_base(self):
        from ai.banana_client import DEFAULT_API_BASE, _resolve_api_base
        try:
            from config import Config
            if getattr(Config, 'BANANA_AI_API_BASE', '').strip():
                assert _resolve_api_base() == Config.BANANA_AI_API_BASE.strip().rstrip('/')
            else:
                assert _resolve_api_base() == DEFAULT_API_BASE
        except Exception:
            assert _resolve_api_base() == DEFAULT_API_BASE

    def test_ask_path_constant(self):
        from ai.banana_client import ASK_PATH
        assert ASK_PATH == '/agent/ask/'
