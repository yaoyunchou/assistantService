"""配置持久化回归测试：验证「后台运行 / 启动不弹窗」偏好不会被覆盖。

历史 bug（2026-11-16）：用户选 headless=True 后重启 exe 又变回 False，
根因有三处：
  1. ensure_visible() 无条件 save_config({'headless': False})
  2. 淘宝/闲鱼页面加载时自动 POST /api/settings/headless {headless: false} 并落盘
  3. main.py 只认 AUTO_OPEN_BROWSER（硬编码 True），配置文件里的开关不生效

这些测试锁住修复后的行为，防止回退。
"""
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[2] / 'src'
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


@pytest.fixture()
def config_manager(tmp_path, monkeypatch):
    """构造一个指向临时文件的 ConfigManager，避免污染真实 app_config.toml。"""
    from utils.toml_helper import dump_toml
    from utils.config_manager import ConfigManager

    cfg_file = tmp_path / 'app_config.toml'
    dump_toml({'headless': True}, cfg_file)
    return ConfigManager(config_file=str(cfg_file)), cfg_file


def test_save_config_merges_and_persists_headless(config_manager):
    """save_config 只覆盖传入的 key，其他 key 保留。"""
    cm, cfg_file = config_manager
    assert cm.save_config({'start_minimized': True}) is True

    from utils.toml_helper import load_toml
    data = load_toml(cfg_file)
    assert data['headless'] is True, '未传的 headless 不应被丢弃'
    assert data['start_minimized'] is True


class _FakePool:
    """最小化的 BrowserPool 替身，用于测 ensure_visible 是否写盘。"""

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.restart_calls = 0

    def restart_browser_context(self, **_kw):
        self.restart_calls += 1
        return True


def test_ensure_visible_does_not_persist_by_default(monkeypatch, config_manager):
    """ensure_visible() 默认不允许写盘 —— 临时弹窗不能覆盖用户偏好。"""
    import inspect

    from spider.query_manager import BrowserPool

    sig = inspect.signature(BrowserPool.ensure_visible)
    assert sig.parameters['persist'].default is False, '默认必须是 persist=False'

    src = inspect.getsource(BrowserPool.ensure_visible)
    assert "save_config({'headless': False})" in src
    # 写盘必须被 persist 保护
    assert 'if persist:' in src


def test_config_class_has_start_minimized_and_reads_it():
    """Config 必须声明 START_MINIMIZED，且 _load_config_from_file 会读取它。"""
    from config import Config

    assert hasattr(Config, 'START_MINIMIZED'), '缺少 START_MINIMIZED 配置项'

    # config 是包，Config 由 config.py 动态加载 → 必须读源文件而不是模块对象
    source = (_SRC / 'config.py').read_text(encoding='utf-8')
    assert "'start_minimized' in saved_config" in source
    assert "'auto_open_browser' in saved_config" in source


def test_load_config_from_file_applies_launch_flags(tmp_path, monkeypatch):
    """app_config.toml 里的 start_minimized / auto_open_browser 必须真的生效。"""
    from utils.toml_helper import dump_toml
    import utils.config_manager as cm_module
    from config import Config

    cfg_file = tmp_path / 'app_config.toml'
    dump_toml({'start_minimized': True, 'auto_open_browser': False}, cfg_file)

    monkeypatch.setattr(
        cm_module, '_config_manager', cm_module.ConfigManager(config_file=str(cfg_file))
    )

    import config as config_module
    config_module._config_py_module._load_config_from_file()

    assert Config.START_MINIMIZED is True
    assert Config.AUTO_OPEN_BROWSER is False


def test_config_manager_exposes_start_minimized(config_manager):
    cm, _ = config_manager
    snapshot = cm.get_config()
    assert 'start_minimized' in snapshot
    assert 'auto_open_browser' in snapshot
