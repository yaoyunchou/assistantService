"""局域网 MCP：地址校验、本应用接口、现有浏览器转发。"""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from flask import Flask, jsonify, request

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ai.mcp.app_api import call_app_api, list_app_apis
from ai.mcp.browser_tools import browser_navigate, browser_request, resolve_page_url
from ai.mcp.lan_guard import LanOnlyMiddleware, client_host_allowed, is_lan_address
from ai.mcp.lan_server import _uvicorn_config, build_mcp, should_listen


ORDER_LIST_PATH = "/api/pinduoduo/erp-delivering/pending-list"
ERP_PAGE = "https://mms.pinduoduo.com/erp/order/all"


def _app() -> Flask:
    app = Flask(__name__)

    @app.get("/health")
    def health():
        """健康检查"""
        return jsonify({"ok": True})

    @app.post(ORDER_LIST_PATH)
    def pending_list():
        """待发货订单列表"""
        return jsonify({"success": True, "rows": [{"orderId": 1}, {"orderId": 2}]})

    @app.get("/api/pinduoduo/erp-order/presell-records")
    def presell_records():
        """预售订单记录"""
        return jsonify({"success": True, "page": request.args.get("page")})

    @app.get("/ecommerce/order")
    def order_page():
        """这是页面，不是接口"""
        return "<html>order</html>"

    return app


def test_lan_address_allows_private_and_loopback():
    assert is_lan_address("127.0.0.1") is True
    assert is_lan_address("::1") is True
    assert is_lan_address("192.168.1.8") is True
    assert is_lan_address("10.1.2.3") is True
    assert is_lan_address("172.16.5.5") is True
    assert is_lan_address("::ffff:192.168.0.9") is True


def test_lan_address_rejects_public_and_junk():
    assert is_lan_address("8.8.8.8") is False
    assert is_lan_address("1.1.1.1") is False
    assert is_lan_address("172.32.0.1") is False
    assert is_lan_address("169.254.1.1") is False
    assert is_lan_address("") is False
    assert is_lan_address("not-an-ip") is False


def test_forwarded_header_does_not_grant_access():
    scope = {
        "type": "http",
        "client": ("8.8.8.8", 443),
        "headers": [(b"x-forwarded-for", b"192.168.1.1")],
    }
    assert client_host_allowed(scope) is False
    assert client_host_allowed({"type": "http", "client": ("192.168.0.2", 50000)}) is True
    assert client_host_allowed({"type": "http"}) is False


def test_middleware_rejects_public_ip():
    called = {}

    async def app(scope, receive, send):
        called["hit"] = True

    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    asyncio.run(LanOnlyMiddleware(app)(
        {"type": "http", "client": ("1.2.3.4", 9)},
        receive,
        send,
    ))
    assert "hit" not in called
    assert sent[0]["status"] == 403


def test_list_includes_order_apis_and_skips_html_pages():
    catalog = list_app_apis(_app())
    paths = {row["path"]: row for row in catalog["apis"]}
    assert ORDER_LIST_PATH in paths
    assert "POST" in paths[ORDER_LIST_PATH]["methods"]
    assert "待发货" in paths[ORDER_LIST_PATH]["summary"]
    assert "/api/pinduoduo/erp-order/presell-records" in paths
    assert "/health" in paths
    assert "/ecommerce/order" not in paths


def test_call_app_api_returns_order_list():
    result = call_app_api(_app(), "POST", ORDER_LIST_PATH, json_body={})
    assert result["ok"] is True
    assert result["status"] == 200
    body = json.loads(result["body"])
    assert body["rows"][0]["orderId"] == 1


def test_call_app_api_passes_query():
    result = call_app_api(
        _app(),
        "GET",
        "/api/pinduoduo/erp-order/presell-records",
        query={"page": "2"},
    )
    assert result["ok"] is True
    assert json.loads(result["body"])["page"] == "2"


def test_call_app_api_rejects_unknown_and_external():
    app = _app()
    missing = call_app_api(app, "GET", "/api/no-such")
    assert missing["ok"] is False
    assert "未注册" in missing["error"]

    external = call_app_api(app, "GET", "http://evil.test/api/pinduoduo/erp-delivering/pending-list")
    assert external["ok"] is False
    assert "主机名" in external["error"]

    scheme_relative = call_app_api(app, "GET", "//evil.test/api/health")
    assert scheme_relative["ok"] is False

    wrong_method = call_app_api(app, "GET", ORDER_LIST_PATH)
    assert wrong_method["ok"] is False
    assert "POST" in wrong_method["allowed_methods"]


def test_call_app_api_truncates_large_body():
    app = Flask(__name__)

    @app.get("/api/blob")
    def blob():
        return "x" * 50

    result = call_app_api(app, "GET", "/api/blob", max_chars=10)
    assert result["ok"] is True
    assert result["truncated"] is True
    assert result["body"] == "x" * 10
    assert result["total_chars"] == 50


class _Page:
    def __init__(self):
        self.url = ERP_PAGE
        self.seen = None

    def goto(self, url, wait_until="domcontentloaded", timeout=0):
        self.url = url

    def title(self):
        return "全部订单"

    def evaluate(self, script, arg):
        self.seen = arg
        return {
            "status": 200,
            "ok": True,
            "url": arg["url"],
            "body": '{"success":true,"result":{"list":[{"orderId":9}]}}',
            "truncated": False,
            "totalChars": 48,
        }


class _Pool:
    def __init__(self):
        self.page = _Page()

    def execute(self, fn, timeout=60):
        return fn(self.page)


def test_browser_navigate_uses_pool_and_does_not_launch():
    pool = _Pool()
    result = browser_navigate(pool, "https://mms.pinduoduo.com/erp/order/audit")
    assert result["ok"] is True
    assert result["title"] == "全部订单"
    assert pool.page.url.endswith("/erp/order/audit")
    assert browser_navigate(None, "https://example.com")["ok"] is False


def test_resolve_page_url_keeps_order_list_on_the_erp_host():
    assert resolve_page_url(ERP_PAGE, "/escort/order/list") == (
        "https://mms.pinduoduo.com/escort/order/list"
    )
    with pytest.raises(ValueError):
        resolve_page_url(ERP_PAGE, "https://evil.test/escort/order/list")


def test_browser_request_fetches_order_list_in_the_current_page():
    pool = _Pool()
    result = browser_request(
        pool,
        "/escort/order/list",
        method="POST",
        json_body={"orderStatus": "WAIT_SHIP", "page": 1, "pageSize": 50},
    )
    assert result["ok"] is True
    assert pool.page.seen["url"] == "https://mms.pinduoduo.com/escort/order/list"
    assert pool.page.seen["method"] == "POST"
    assert "WAIT_SHIP" in pool.page.seen["body"]
    body = json.loads(result["body"])
    assert body["result"]["list"][0]["orderId"] == 9

    blocked = browser_request(pool, "https://evil.test/escort/order/list")
    assert blocked["ok"] is False
    assert "escort/order/list" in blocked["error"]


def test_should_listen_skips_dev_reloader_parent(monkeypatch):
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    assert should_listen() is False

    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    assert should_listen() is True

    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    assert should_listen() is True


def test_windowed_exe_can_build_uvicorn_config():
    """打包后的窗口程序没有控制台，stdout 是 None，不能再走 uvicorn 默认日志。"""
    saved_out, saved_err = sys.stdout, sys.stderr
    sys.stdout = None
    sys.stderr = None
    try:
        cfg = _uvicorn_config(object(), "127.0.0.1", 8890)
    finally:
        sys.stdout, sys.stderr = saved_out, saved_err
    assert cfg.log_config is None
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 8890


def test_usage_guide_tells_agent_how_to_install_and_call():
    from ai.mcp.guide import load_usage_guide

    text = load_usage_guide()
    assert "mcpServers" in text
    assert "8890/mcp" in text
    assert "call_app_api" in text
    assert "/escort/order/list" in text
    assert "playwright_server.py" in text

    mcp = build_mcp(_app(), _Pool())
    assert "call_app_api" in (mcp.instructions or "")
    assert "ruyi://guide" in mcp._resource_manager._resources
    guide = asyncio.run(mcp._tool_manager.get_tool("get_usage_guide").fn())
    assert "mcp.json" in guide


def test_mcp_tools_cover_app_apis_and_page_order_list():
    mcp = build_mcp(_app(), _Pool())
    names = {tool.name for tool in mcp._tool_manager.list_tools()}
    assert "get_usage_guide" in names
    assert "list_app_apis" in names
    assert "call_app_api" in names
    assert "browser_request" in names
    assert "browser_navigate" in names

    request_tool = mcp._tool_manager.get_tool("browser_request")
    assert "/escort/order/list" in request_tool.description
    call_tool = mcp._tool_manager.get_tool("call_app_api")
    assert ORDER_LIST_PATH in call_tool.description

    listed = json.loads(asyncio.run(mcp._tool_manager.get_tool("list_app_apis").fn()))
    assert ORDER_LIST_PATH in {row["path"] for row in listed["apis"]}

    called = json.loads(asyncio.run(
        mcp._tool_manager.get_tool("call_app_api").fn(
            method="POST",
            path=ORDER_LIST_PATH,
            json={},
        )
    ))
    assert called["ok"] is True
    assert json.loads(called["body"])["rows"][1]["orderId"] == 2
