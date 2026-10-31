"""pytest 全局 fixture。"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = REPO_ROOT / 'src'


def pytest_addoption(parser):
    parser.addoption(
        '--run-online',
        action='store_true',
        default=False,
        help='运行标记为 online 的测试',
    )
    parser.addoption(
        '--run-playwright',
        action='store_true',
        default=False,
        help='运行标记为 playwright 的集成测试',
    )
    parser.addoption(
        '--run-integration',
        action='store_true',
        default=False,
        help='运行标记为 integration 的测试',
    )
    parser.addoption(
        '--run-live-feishu',
        action='store_true',
        default=False,
        help='运行标记为 live_feishu 的飞书联调测试',
    )


@pytest.fixture(scope='session')
def src_root() -> Path:
    return SRC_ROOT


def pytest_collection_modifyitems(config, items):
    if not config.getoption('--run-online'):
        skip_online = pytest.mark.skip(reason='需要 --run-online')
        for item in items:
            if 'online' in item.keywords:
                item.add_marker(skip_online)

    if not config.getoption('--run-playwright'):
        skip_pw = pytest.mark.skip(reason='需要 --run-playwright')
        for item in items:
            if 'playwright' in item.keywords:
                item.add_marker(skip_pw)

    if not config.getoption('--run-integration'):
        skip_int = pytest.mark.skip(reason='需要 --run-integration')
        for item in items:
            if 'integration' in item.keywords:
                item.add_marker(skip_int)

    if not config.getoption('--run-live-feishu'):
        skip_feishu = pytest.mark.skip(reason='需要 --run-live-feishu')
        for item in items:
            if 'live_feishu' in item.keywords:
                item.add_marker(skip_feishu)


@pytest.fixture(autouse=True)
def _reset_notify_dedup():
    """每个测试重置登录二维码 Webhook 去重状态。"""
    try:
        from notify.dedup import reset_for_tests
        reset_for_tests()
    except ImportError:
        pass
    yield
    try:
        from notify.dedup import reset_for_tests
        reset_for_tests()
    except ImportError:
        pass
