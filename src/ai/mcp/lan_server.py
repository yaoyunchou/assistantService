"""局域网 MCP 服务。

Agent 通过 Streamable HTTP 操作现有爬虫浏览器，并调用本应用已注册接口。
不新开 Chrome，也不做登录。非局域网地址在传输层直接拒绝。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import threading
from typing import Any

from ai.mcp.app_api import call_app_api
from ai.mcp.app_api import list_app_apis as list_registered_apis
from ai.mcp.browser_tools import (
    browser_click,
    browser_evaluate,
    browser_fill,
    browser_get_text,
    browser_navigate,
    browser_press,
    browser_request,
    browser_screenshot,
    browser_snapshot,
    browser_wait_for,
)
from ai.mcp.guide import load_usage_guide
from ai.mcp.lan_guard import LanOnlyMiddleware, is_lan_address
from ai.mcp.nest_api import register_nest_tools

logger = logging.getLogger("ai.mcp.lan")

_lock = threading.Lock()
_uvicorn = None
_thread: threading.Thread | None = None


def should_listen() -> bool:
    """热重载的父进程不监听，避免和子进程抢端口。

    ``dev.py`` 会把 ``APP_ENV`` 设为 development，父进程没有
    ``WERKZEUG_RUN_MAIN``。真正服务的子进程、以及生产入口都会监听。
    """
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        return True
    return (os.getenv("APP_ENV") or "").strip().lower() != "development"


def _dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _lan_urls(port: int) -> list[str]:
    urls = [f"http://127.0.0.1:{port}/mcp"]
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            ip = probe.getsockname()[0]
        finally:
            probe.close()
        if is_lan_address(ip) and not str(ip).startswith("127."):
            urls.append(f"http://{ip}:{port}/mcp")
    except Exception:
        pass
    return urls


def _port_free(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def build_mcp(app, pool):
    """组装 MCP 服务。工具闭包绑定当前进程里的 Flask 应用和浏览器池。"""
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.utilities.types import Image
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "局域网 MCP 需要 mcp 2（from mcp.server.mcpserver import MCPServer）"
        ) from exc

    guide = load_usage_guide()
    mcp = MCPServer(name="如意助手", instructions=guide)

    @mcp.resource(
        "ruyi://guide",
        name="usage-guide",
        title="局域网 MCP 安装与使用",
        description="智能体如何把本服务装进客户端，以及如何调用订单列表和本应用接口。",
        mime_type="text/markdown",
    )
    def usage_guide() -> str:
        return guide

    @mcp.tool(name="get_usage_guide", structured_output=False)
    async def get_usage_guide_tool() -> str:
        """返回本 MCP 的安装与使用说明。还不知道怎么连接或调用时先读这份。"""
        return guide

    @mcp.tool(name="list_app_apis", structured_output=False)
    async def list_app_apis_tool() -> str:
        """列出本应用已注册的 /api/* 与 /health，包括订单列表、商品、定时任务等全部接口。"""
        data = await asyncio.to_thread(list_registered_apis, app)
        return _dumps(data)

    @mcp.tool(name="call_app_api", structured_output=False)
    async def call_app_api_tool(
        method: str,
        path: str,
        query: Any = None,
        json: Any = None,
    ) -> str:
        """调用本应用已注册接口。path 只能是 /api/... 或 /health，不能带主机名。

        订单列表可以直接调这些路径：
        POST /api/pinduoduo/erp-delivering/pending-list 待发货列表；
        POST /api/pinduoduo/erp-audit/pending 待审核列表；
        POST /api/pinduoduo/erp-presell/collect 预售订单；
        POST /api/pinduoduo/sync-erp-orders 全部订单同步；
        POST /api/order_1688/execute 1688 待收货订单。
        页面内部接口（如 /escort/order/list）不在这里，用 browser_request。
        """
        data = await asyncio.to_thread(
            call_app_api, app, method, path, query, json,
        )
        return _dumps(data)

    @mcp.tool(name="browser_navigate", structured_output=False)
    async def browser_navigate_tool(url: str) -> str:
        """在现有爬虫浏览器里打开网址，不新开 Chrome。"""
        data = await asyncio.to_thread(browser_navigate, pool, url)
        return _dumps(data)

    @mcp.tool(name="browser_snapshot", structured_output=False)
    async def browser_snapshot_tool() -> str:
        """读取当前爬虫页面的网址、标题和可见文本。"""
        data = await asyncio.to_thread(browser_snapshot, pool)
        return _dumps(data)

    @mcp.tool(name="browser_screenshot", structured_output=False)
    async def browser_screenshot_tool(full_page: bool = False):
        """截取当前爬虫页面。full_page 为 true 时截整页。"""
        data = await asyncio.to_thread(browser_screenshot, pool, full_page)
        if not data.get("ok"):
            return _dumps(data)
        png = data.get("png") or b""
        if not png:
            return _dumps({"ok": False, "error": "截图为空"})
        return Image(data=png, format="png")

    @mcp.tool(name="browser_click", structured_output=False)
    async def browser_click_tool(selector: str) -> str:
        """点击当前爬虫页面上的元素。selector 为 CSS 选择器。"""
        data = await asyncio.to_thread(browser_click, pool, selector)
        return _dumps(data)

    @mcp.tool(name="browser_fill", structured_output=False)
    async def browser_fill_tool(selector: str, value: str) -> str:
        """在当前爬虫页面的输入框里填写文本。"""
        data = await asyncio.to_thread(browser_fill, pool, selector, value)
        return _dumps(data)

    @mcp.tool(name="browser_press", structured_output=False)
    async def browser_press_tool(key: str, selector: str = "") -> str:
        """按键。给出 selector 时先聚焦该元素。key 例如 Enter、Control+A。"""
        data = await asyncio.to_thread(browser_press, pool, key, selector)
        return _dumps(data)

    @mcp.tool(name="browser_evaluate", structured_output=False)
    async def browser_evaluate_tool(script: str) -> str:
        """在当前爬虫页面执行 JavaScript，并返回结果。"""
        data = await asyncio.to_thread(browser_evaluate, pool, script)
        return _dumps(data)

    @mcp.tool(name="browser_get_text", structured_output=False)
    async def browser_get_text_tool(selector: str) -> str:
        """读取当前爬虫页面上某个元素的文本。"""
        data = await asyncio.to_thread(browser_get_text, pool, selector)
        return _dumps(data)

    @mcp.tool(name="browser_wait_for", structured_output=False)
    async def browser_wait_for_tool(selector: str, timeout: float = 30000) -> str:
        """等待元素出现。timeout 单位是毫秒。"""
        data = await asyncio.to_thread(browser_wait_for, pool, selector, timeout)
        return _dumps(data)

    @mcp.tool(name="browser_request", structured_output=False)
    async def browser_request_tool(
        url: str,
        method: str = "GET",
        json: Any = None,
        headers: dict | None = None,
    ) -> str:
        """在当前爬虫页面里请求它所在站点的接口，带上页面登录态。

        用于 Flask 没有单独封装、但页面自己能调的接口。
        拼多多 ERP 订单列表：先打开 https://mms.pinduoduo.com/erp/order/all ，
        再 POST /escort/order/list ，json 里带 orderStatus、page、pageSize。
        orderStatus 常用 WAIT_CHECK（待审核）、WAIT_SHIP（待发货）、SHIPPED（已发货）。
        不能请求别的主机。
        """
        data = await asyncio.to_thread(
            browser_request, pool, url, method, json, headers,
        )
        return _dumps(data)

    register_nest_tools(mcp)
    return mcp


def _uvicorn_config(asgi_app, host: str, port: int):
    """组装 uvicorn。

    打包后的窗口程序没有控制台，``sys.stdout`` 是 ``None``。uvicorn 默认日志
    会调用 ``sys.stdout.isatty()``，启动直接失败，而且异常只打到看不见的控制台。
    这里关掉它自带的日志配置，沿用应用自己的文件日志。
    """
    import uvicorn

    return uvicorn.Config(
        asgi_app,
        host=host,
        port=port,
        log_level="info",
        access_log=False,
        log_config=None,
    )


def _run_server(server) -> None:
    try:
        server.run()
    except Exception:
        logger.exception("局域网 MCP 线程退出")


def start_lan_mcp(app, browser_pool) -> None:
    """在守护线程里启动。路由注册完成后再调用。"""
    global _uvicorn, _thread
    if not should_listen():
        logger.info("开发热重载父进程不启动局域网 MCP")
        return
    try:
        from config import Config
    except Exception:
        logger.warning("读取 MCP 配置失败，跳过局域网 MCP", exc_info=True)
        return
    if not getattr(Config, "MCP_ENABLED", True):
        logger.info("局域网 MCP 已关闭（MCP_ENABLED）")
        return

    host = getattr(Config, "MCP_HOST", "0.0.0.0") or "0.0.0.0"
    port = int(getattr(Config, "MCP_PORT", 8890) or 8890)

    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        if not _port_free(host, port):
            logger.error("局域网 MCP 端口 %s:%s 已被占用，未启动", host, port)
            print(f"[MCP] 端口 {host}:{port} 已被占用，局域网 MCP 未启动")
            return
        try:
            mcp = build_mcp(app, browser_pool)
            starlette_app = mcp.streamable_http_app(
                streamable_http_path="/mcp",
                stateless_http=True,
                host=host,
            )
            config = _uvicorn_config(LanOnlyMiddleware(starlette_app), host, port)
            import uvicorn

            server = uvicorn.Server(config)
        except Exception:
            logger.exception("组装局域网 MCP 失败")
            print("[MCP] 组装失败，局域网 MCP 未启动")
            return

        thread = threading.Thread(target=_run_server, args=(server,), name="lan-mcp", daemon=True)
        thread.start()
        _uvicorn = server
        _thread = thread

    urls = " ，".join(_lan_urls(port))
    logger.info("局域网 MCP 已启动: %s", urls)
    print(f"[MCP] 局域网 MCP 已启动: {urls}")
    print("[MCP] 仅局域网可访问，不需要登录。请不要把这个端口做到路由器端口转发。")


def stop_lan_mcp() -> None:
    """通知 uvicorn 退出。"""
    global _uvicorn, _thread
    with _lock:
        server = _uvicorn
        thread = _thread
        _uvicorn = None
        _thread = None
    if server is not None:
        server.should_exit = True
    if thread is not None and thread.is_alive():
        thread.join(timeout=2)
