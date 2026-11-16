"""启动界面策略回归测试。

锁住 2026-11-16 的 bug：为了让程序「后台驻留」，启动流程曾直接跳过
``create_native_window()``，导致 webview 窗口对象从未创建。
而 ``webview.start()`` 只能在主线程调用，托盘线程永远补不回来 ——
于是用户点托盘「打开界面」只会在系统浏览器里打开，原生窗口彻底消失。

核心不变量：**只要 use_native_window=True，就一定要创建窗口**，
「后台驻留」只改变 ``hidden``，不改变「是否创建」。
"""
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[2] / 'src'
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _main_module():
    """以惰性方式导入 main（它会初始化日志等副作用）。"""
    import main
    return main


def test_native_window_default_creates_visible_window():
    mode = _main_module().resolve_launch_mode(
        use_native_window=True,
        start_minimized=False,
        tray_enabled=True,
        auto_open_browser=True,
    )
    assert mode['create_native_window'] is True
    assert mode['window_hidden'] is False
    assert mode['open_browser'] is False


def test_start_minimized_still_creates_native_window():
    """★ 回归重点：后台驻留必须「创建但隐藏」，不能跳过创建。"""
    mode = _main_module().resolve_launch_mode(
        use_native_window=True,
        start_minimized=True,
        tray_enabled=True,
        auto_open_browser=False,
    )
    assert mode['create_native_window'] is True, (
        '后台驻留时若跳过创建窗口，托盘将无法唤起原生窗口（webview.start 必须在主线程）'
    )
    assert mode['window_hidden'] is True, '后台驻留应把窗口创建为隐藏'
    assert mode['open_browser'] is False


def test_start_minimized_ignored_without_tray():
    """没有托盘时强制显示窗口，否则用户没有任何入口打开界面。"""
    mode = _main_module().resolve_launch_mode(
        use_native_window=True,
        start_minimized=True,
        tray_enabled=False,
        auto_open_browser=True,
    )
    assert mode['create_native_window'] is True
    assert mode['window_hidden'] is False, '无托盘时不应隐藏，否则无法打开界面'


def test_browser_mode_auto_opens_when_not_minimized():
    mode = _main_module().resolve_launch_mode(
        use_native_window=False,
        start_minimized=False,
        tray_enabled=True,
        auto_open_browser=True,
    )
    assert mode['create_native_window'] is False
    assert mode['open_browser'] is True


def test_browser_mode_respects_start_minimized():
    mode = _main_module().resolve_launch_mode(
        use_native_window=False,
        start_minimized=True,
        tray_enabled=True,
        auto_open_browser=True,
    )
    assert mode['create_native_window'] is False
    assert mode['open_browser'] is False, '后台驻留时不应自动弹浏览器'


def test_browser_mode_respects_auto_open_false():
    mode = _main_module().resolve_launch_mode(
        use_native_window=False,
        start_minimized=False,
        tray_enabled=True,
        auto_open_browser=False,
    )
    assert mode['open_browser'] is False


@pytest.mark.parametrize('use_native', [True])
@pytest.mark.parametrize('start_min', [True, False])
@pytest.mark.parametrize('tray', [True, False])
def test_native_window_always_created(use_native, start_min, tray):
    """穷举：只要选了原生窗口，就永远会创建窗口对象。"""
    mode = _main_module().resolve_launch_mode(
        use_native_window=use_native,
        start_minimized=start_min,
        tray_enabled=tray,
        auto_open_browser=True,
    )
    assert mode['create_native_window'] is True, (
        f'use_native_window={use_native} start_minimized={start_min} tray={tray} '
        '时仍未创建原生窗口，托盘将退化成浏览器打开'
    )
