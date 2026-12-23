"""局域网 MCP 里的 Nest 云端工具。不访问真实 Nest。"""
import asyncio
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ai.mcp.lan_server import build_mcp
from ai.mcp import nest_api
from ai.mcp.nest_api import (
    assistant_query,
    error_message,
    nest_call,
    records_query,
    unwrap_data,
)


class _Pool:
    pass


def _app():
    from flask import Flask
    return Flask(__name__)


def test_unwrap_and_error_message():
    assert unwrap_data({"code": 0, "data": {"online": []}}) == {"online": []}
    assert unwrap_data({"list": [1]}) == {"list": [1]}
    assert error_message({"message": "未找到助手"}, 404) == "未找到助手"
    assert "不能为空" in error_message(
        {"message": [{"constraints": {"isNotEmpty": "订单号不能为空"}}]},
        400,
    )


def test_records_query_uses_shipping_dates():
    query = records_query(page=2, page_size=20, start_date="2026-07-01", end_date="2026-07-15", order_no="2601")
    assert query["page"] == 2
    assert query["pageSize"] == 20
    assert query["shippingDateStart"] == "2026-07-01"
    assert query["shippingDateEnd"] == "2026-07-15"
    assert query["orderNo"] == "2601"
    assert "startDate" not in query


def test_assistant_query_defaults_to_this_machine(monkeypatch):
    monkeypatch.setattr(nest_api, "default_assistant_key", lambda: "erp-001")
    assert assistant_query() == {"assistantKey": "erp-001"}
    assert assistant_query("erp-dev-001", "sock-1") == {
        "assistantKey": "erp-dev-001",
        "socketId": "sock-1",
    }


def test_missing_device_key_does_not_call_network(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("不应发请求")

    monkeypatch.setattr(nest_api, "_http_json", boom)
    monkeypatch.setattr(nest_api, "device_key", lambda: "")
    monkeypatch.setattr(nest_api, "manual_token", lambda: "")
    nest_api._clear_tokens()
    result = nest_call("GET", "/assistant/pinduoduo/connections", quick=True)
    assert result["ok"] is False
    assert "NEST_API_DEVICE_KEY" in result["error"]


def test_nest_call_logs_in_then_unwraps_data(monkeypatch):
    calls = []

    def fake_http(url, method="GET", body=None, headers=None, timeout=90):
        calls.append((method, url, body, headers))
        if url.endswith("/auth/login-with-device-key"):
            return 201, {"data": {"access_token": "token-a", "refresh_token": "token-r"}}
        return 200, {"code": 0, "data": {"online": [{"assistantKey": "erp-001"}]}}

    monkeypatch.setattr(nest_api, "_http_json", fake_http)
    monkeypatch.setattr(nest_api, "device_key", lambda: "key.secret")
    monkeypatch.setattr(nest_api, "manual_token", lambda: "")
    monkeypatch.setattr(nest_api, "resolve_nest_api_base", lambda: "https://nest.example/xcx/api/v1")
    nest_api._clear_tokens()
    result = nest_call("GET", "/assistant/pinduoduo/connections", quick=True)
    assert result["ok"] is True
    assert result["data"]["online"][0]["assistantKey"] == "erp-001"
    assert calls[0][0] == "POST"
    assert calls[0][2] == {"device_key": "key.secret"}
    assert calls[1][0] == "GET"
    assert calls[1][3]["Authorization"] == "Bearer token-a"
    assert "/assistant/pinduoduo/connections" in calls[1][1]
    nest_api._clear_tokens()


def test_mcp_exposes_nest_cursor_tools_and_guide():
    mcp = build_mcp(_app(), _Pool())
    names = {tool.name for tool in mcp._tool_manager.list_tools()}
    for name in (
        "auth_status",
        "list_online_assistants",
        "pdd_erp_audit_pending",
        "pdd_erp_audit_submit",
        "pdd_erp_delivering_print_ship",
        "pdd_erp_delivered_records",
    ):
        assert name in names
    assert "list_online_assistants" in (mcp.instructions or "")
    guide = asyncio.run(mcp._tool_manager.get_tool("get_usage_guide").fn())
    assert "pdd_erp_delivered_records" in guide
