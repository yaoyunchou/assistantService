"""Socket.IO 启动连接：先握手再升级 WebSocket，失败后继续重试。"""
import sys
import threading
import time
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / 'src'
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


class _FakeClient:
    def __init__(self, index, factory, **kwargs):
        self.index = index
        self.factory = factory
        self.kwargs = kwargs
        self.connect_kwargs = None
        self.sid = f'sid-{index}'
        self._release = threading.Event()
        self.handlers = {}

    def event(self, fn):
        self.handlers[fn.__name__] = fn
        return fn

    def on(self, name):
        def deco(fn):
            self.handlers[name] = fn
            return fn
        return deco

    def connect(self, url, **kwargs):
        self.connect_kwargs = kwargs
        self.url = url
        self.factory.attempts.append(self)
        if self.index == 1:
            raise ConnectionError('Connection error')
        connect_handler = self.handlers.get('connect')
        if connect_handler:
            connect_handler()

    def wait(self):
        self.factory.wait_entered.set()
        self._release.wait(timeout=3)

    def disconnect(self):
        self._release.set()
        handler = self.handlers.get('disconnect')
        if handler:
            handler()

    def emit(self, *args, **kwargs):
        return None


class _Factory:
    def __init__(self):
        self.n = 0
        self.attempts = []
        self.wait_entered = threading.Event()

    def __call__(self, **kwargs):
        self.n += 1
        return _FakeClient(self.n, self, **kwargs)


def _install_fake_socketio(factory):
    import types
    mod = types.ModuleType('socketio')
    mod.Client = factory
    sys.modules['socketio'] = mod


def test_connect_handshakes_then_upgrades_and_retries_after_failure():
    from utils.websocket_client import WebSocketClientManager

    factory = _Factory()
    _install_fake_socketio(factory)
    mgr = WebSocketClientManager()
    assert mgr._reconnect_interval == 600.0
    mgr._reconnect_interval = 0.05

    result = mgr.connect(
        host='https://nestapi.xfysj.top',
        port=443,
        path='xcx/socket.io',
        assistant_key='erp-001',
    )
    assert result['success'] is True
    assert result['assistant_key_configured'] is True
    assert 'assistantKey=erp-001' in result['url']

    assert factory.wait_entered.wait(timeout=2), '第二次握手成功后应保持连接'
    assert mgr._auto_reconnect is True
    assert [c.connect_kwargs['transports'] for c in factory.attempts] == [
        ['polling', 'websocket'],
        ['polling', 'websocket'],
    ]
    assert factory.attempts[0].kwargs['request_timeout'] == 20
    status = mgr.get_status()
    assert status['connected'] is True
    assert status['sid'] == 'sid-2'

    stopped = mgr.disconnect()
    assert stopped['success'] is True
    assert mgr._auto_reconnect is False
    time.sleep(0.2)
    assert len(factory.attempts) == 2
    assert mgr.get_status()['connected'] is False
