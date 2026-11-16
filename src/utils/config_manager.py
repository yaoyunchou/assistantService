"""
配置管理器
支持配置的保存、加载和热重载（TOML 格式）
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional
from utils.toml_helper import load_toml, dump_toml, migrate_json_to_toml

# Config 不在模块顶部导入，以避免循环导入：
#   config/__init__.py → exec_module(config.py) → _load_config_from_file()
#   → import config_manager → from config import Config（此时 config 包尚未导出 Config）
# 改为在各方法内部懒加载，调用时 config 包已完全初始化。
def _cfg():
    """懒加载 Config 类，避免模块级循环导入。"""
    from config import Config  # noqa: PLC0415
    return Config

_APP_CONFIG_HEADER = """\
===== 如意助手 应用配置 =====
修改后重启应用生效（部分配置支持热重载）"""


class ConfigManager:
    """配置管理器"""
    
    def __init__(self, config_file: Optional[str] = None):
        """
        初始化配置管理器
        
        Args:
            config_file: 配置文件路径，None则使用默认路径
        """
        if config_file:
            self.config_file = Path(config_file)
        else:
            if getattr(sys, 'frozen', False):
                exe_dir = Path(sys.executable).parent
                base = exe_dir
            else:
                base = Path(__file__).parent.parent.parent
            self.config_file = base / 'app_config.toml'
            # 首次升级：自动把旧 JSON 迁移为 TOML
            migrate_json_to_toml(
                base / 'app_config.json',
                self.config_file,
                header=_APP_CONFIG_HEADER,
            )
        
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
    
    def get_config(self) -> Dict[str, Any]:
        """
        获取当前配置
        
        Returns:
            配置字典
        """
        C = _cfg()
        return {
            'host': C.HOST,
            'port': C.PORT,
            'headless': C.HEADLESS,
            'window_width': C.WINDOW_WIDTH,
            'window_height': C.WINDOW_HEIGHT,
            'window_min_width': C.WINDOW_MIN_WIDTH,
            'window_min_height': C.WINDOW_MIN_HEIGHT,
            'window_resizable': C.WINDOW_RESIZABLE,
            'tray_enabled': C.TRAY_ENABLED,
            'use_native_window': C.USE_NATIVE_WINDOW,
            'auto_open_browser': C.AUTO_OPEN_BROWSER,
            'start_minimized': C.START_MINIMIZED,
            'log_level': C.LOG_LEVEL,
            'enable_devtools': C.ENABLE_DEVTOOLS,
            'browser_lazy_init': C.BROWSER_LAZY_INIT,
            'browser_idle_timeout': C.BROWSER_IDLE_TIMEOUT,
            'enable_resource_monitor': C.ENABLE_RESOURCE_MONITOR,
            'max_memory_mb': C.MAX_MEMORY_MB,
            'ws_client_enabled': C.WS_CLIENT_ENABLED,
            'ws_client_host': C.WS_CLIENT_HOST,
            'ws_client_port': C.WS_CLIENT_PORT,
            'ws_client_path': C.WS_CLIENT_PATH,
            'ws_client_assistant_key': getattr(C, 'WS_CLIENT_ASSISTANT_KEY', None),
        }
    
    def load_config(self) -> Dict[str, Any]:
        """
        从文件加载配置
        
        Returns:
            配置字典，如果文件不存在返回空字典
        """
        try:
            return load_toml(self.config_file)
        except Exception as e:
            print(f"[ConfigManager] 加载配置文件失败: {e}")
            return {}
    
    def save_config(self, config: Dict[str, Any]) -> bool:
        """
        保存配置到文件（合并写入：仅覆盖入参中出现的 key，其他 key 原样保留）。

        Args:
            config: 待更新的配置字典（可以是部分 key）

        Returns:
            是否保存成功
        """
        try:
            if 'port' in config:
                port = int(config['port'])
                if port < 1024 or port > 65535:
                    raise ValueError(f"端口号必须在1024-65535之间，当前值: {port}")
                config['port'] = port

            existing = self.load_config() or {}
            existing.update(config)
            dump_toml(existing, self.config_file, header=_APP_CONFIG_HEADER)
            return True
        except Exception as e:
            print(f"[ConfigManager] 保存配置文件失败: {e}")
            return False
    
    def apply_config(self, config: Dict[str, Any], require_restart: bool = False) -> Dict[str, Any]:
        """
        应用配置（热重载或标记需要重启）
        
        Args:
            config: 配置字典
            require_restart: 是否标记需要重启
            
        Returns:
            应用结果字典，包含哪些配置已应用，哪些需要重启
        """
        applied = {}
        need_restart = {}
        
        # 只在启动流程里生效的配置：写盘 + 更新内存，但提示需重启才真正生效
        restart_required = ['port', 'host', 'use_native_window', 'auto_open_browser', 'start_minimized', 'tray_enabled']
        # host/port 连内存都不改（改了会让就绪检测和 app.run 用错端口）
        memory_skip = ['port', 'host']
        
        for key, value in config.items():
            is_restart_only = key in restart_required
            if key in memory_skip:
                need_restart[key] = value
                continue
            try:
                self._apply_single_config(key, value)
                if is_restart_only:
                    need_restart[key] = value
                else:
                    applied[key] = value
            except Exception as e:
                print(f"[ConfigManager] 应用配置 {key} 失败: {e}")
        
        return {
            'applied': applied,
            'need_restart': need_restart,
            'require_restart': len(need_restart) > 0 or require_restart
        }
    
    def _apply_single_config(self, key: str, value: Any):
        """
        应用单个配置项
        
        Args:
            key: 配置键
            value: 配置值
        """
        C = _cfg()
        # 可以热重载的配置
        if key == 'headless':
            C.HEADLESS = bool(value)
        elif key == 'window_width':
            C.WINDOW_WIDTH = int(value)
        elif key == 'window_height':
            C.WINDOW_HEIGHT = int(value)
        elif key == 'window_min_width':
            C.WINDOW_MIN_WIDTH = int(value)
        elif key == 'window_min_height':
            C.WINDOW_MIN_HEIGHT = int(value)
        elif key == 'window_resizable':
            C.WINDOW_RESIZABLE = bool(value)
        elif key == 'tray_enabled':
            C.TRAY_ENABLED = bool(value)
        elif key == 'use_native_window':
            C.USE_NATIVE_WINDOW = bool(value)
        elif key == 'auto_open_browser':
            C.AUTO_OPEN_BROWSER = bool(value)
        elif key == 'start_minimized':
            C.START_MINIMIZED = bool(value)
        elif key == 'log_level':
            C.LOG_LEVEL = str(value)
        elif key == 'enable_devtools':
            C.ENABLE_DEVTOOLS = bool(value)
        elif key == 'browser_lazy_init':
            C.BROWSER_LAZY_INIT = bool(value)
        elif key == 'browser_idle_timeout':
            C.BROWSER_IDLE_TIMEOUT = int(value)
        elif key == 'enable_resource_monitor':
            C.ENABLE_RESOURCE_MONITOR = bool(value)
        elif key == 'max_memory_mb':
            C.MAX_MEMORY_MB = int(value)
        elif key == 'ws_client_enabled':
            C.WS_CLIENT_ENABLED = bool(value)
        elif key == 'ws_client_host':
            C.WS_CLIENT_HOST = str(value)
        elif key == 'ws_client_port':
            port = int(value)
            if 1 <= port <= 65535:
                C.WS_CLIENT_PORT = port
        elif key == 'ws_client_path':
            C.WS_CLIENT_PATH = str(value).strip() or C.WS_CLIENT_PATH_DEFAULT
        elif key == 'ws_client_assistant_key':
            if value is None or (isinstance(value, str) and not str(value).strip()):
                C.WS_CLIENT_ASSISTANT_KEY = None
            else:
                C.WS_CLIENT_ASSISTANT_KEY = str(value).strip()
        # 注意：host 和 port 需要重启，不在这里处理
    
    def reload_from_file(self) -> bool:
        """
        从文件重新加载配置并应用
        
        Returns:
            是否成功
        """
        config = self.load_config()
        if not config:
            return False
        
        result = self.apply_config(config)
        return len(result['applied']) > 0


# 全局配置管理器实例
_config_manager: Optional[ConfigManager] = None


def get_config_manager() -> ConfigManager:
    """
    获取全局配置管理器实例
    
    Returns:
        配置管理器实例
    """
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager
