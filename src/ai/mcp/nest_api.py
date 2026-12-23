"""把 nest-cursor 的 Nest 云端接口并进如意局域网 MCP。

智能体不用再单独启动 nest-cursor。这些调用打到 Nest，不是本机 Flask。
待审核、待发货、打印发货、预售采集会由 Nest 转发回在线的如意助手去操作浏览器。
在线列表和已发货记录读的是 Nest 自己的数据。
"""
from __future__ import annotations

import asyncio
import json
import threading
from typing import Any, Optional
from urllib.parse import urlencode

from integrations.nest_client import _http_json, resolve_nest_api_base

_lock = threading.Lock()
_access_token: Optional[str] = None
_refresh_token: Optional[str] = None

_MAX_CHARS = 400_000
_QUICK_TIMEOUT = 30


def _dumps(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, default=str)
    if len(text) <= _MAX_CHARS:
        return text
    return json.dumps(
        {
            "ok": False,
            "truncated": True,
            "total_chars": len(text),
            "error": "Nest 响应过长，已截断。请缩小 pageSize 或加上筛选条件。",
            "preview": text[:_MAX_CHARS],
        },
        ensure_ascii=False,
    )


def _config():
    from config import Config

    return Config


def device_key() -> str:
    """MCP 专用密钥优先，没有再用应用原来的 NEST_DEVICE_KEY。"""
    cfg = _config()
    dedicated = (getattr(cfg, "NEST_API_DEVICE_KEY", None) or "").strip()
    if dedicated:
        return dedicated
    return (getattr(cfg, "NEST_DEVICE_KEY", None) or "").strip()


def manual_token() -> str:
    cfg = _config()
    token = (getattr(cfg, "NEST_API_TOKEN", None) or "").strip()
    if token:
        return token
    return (getattr(cfg, "NEST_JWT", None) or "").strip()


def request_timeout(quick: bool = False) -> int:
    if quick:
        return _QUICK_TIMEOUT
    raw = getattr(_config(), "NEST_API_TIMEOUT_MS", 660_000) or 660_000
    try:
        seconds = int(int(raw) / 1000)
    except (TypeError, ValueError):
        seconds = 660
    return max(seconds, 30)


def default_assistant_key() -> str:
    key = getattr(_config(), "WS_CLIENT_ASSISTANT_KEY", None)
    return (key or "").strip()


def unwrap_data(payload: Any) -> Any:
    """Nest 的 TransformInterceptor 把结果包在 data 里。"""
    if isinstance(payload, dict) and "data" in payload:
        return payload.get("data")
    return payload


def error_message(payload: Any, status: int) -> str:
    if isinstance(payload, dict):
        msg = payload.get("message") or payload.get("msg") or payload.get("error")
        if isinstance(msg, str) and msg.strip():
            return msg.strip()
        if isinstance(msg, list) and msg:
            first = msg[0]
            if isinstance(first, str):
                return first
            if isinstance(first, dict):
                constraints = first.get("constraints")
                if isinstance(constraints, dict) and constraints:
                    return "；".join(str(v) for v in constraints.values())
        raw = payload.get("raw")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()[:500]
    return f"HTTP {status}"


def _clear_tokens() -> None:
    global _access_token, _refresh_token
    with _lock:
        _access_token = None
        _refresh_token = None


def _login(key: str) -> str:
    global _access_token, _refresh_token
    base = resolve_nest_api_base()
    status, resp = _http_json(
        f"{base}/auth/login-with-device-key",
        method="POST",
        body={"device_key": key},
        timeout=request_timeout(quick=True),
    )
    token = _pick(resp, ("access_token", "accessToken", "token"))
    if status not in (200, 201) or not token:
        raise RuntimeError(f"Nest 设备密钥登录失败 HTTP {status}: {error_message(resp, status)}")
    refresh = _pick(resp, ("refresh_token", "refreshToken"))
    with _lock:
        _access_token = token
        _refresh_token = refresh
    return token


def _refresh(refresh: str) -> str:
    global _access_token, _refresh_token
    base = resolve_nest_api_base()
    status, resp = _http_json(
        f"{base}/auth/refresh",
        method="POST",
        body={"refresh_token": refresh},
        timeout=request_timeout(quick=True),
    )
    token = _pick(resp, ("access_token", "accessToken", "token"))
    if status not in (200, 201) or not token:
        raise RuntimeError(f"Nest 刷新 token 失败 HTTP {status}: {error_message(resp, status)}")
    new_refresh = _pick(resp, ("refresh_token", "refreshToken")) or refresh
    with _lock:
        _access_token = token
        _refresh_token = new_refresh
    return token


def _pick(payload: Any, keys: tuple[str, ...]) -> Optional[str]:
    if not isinstance(payload, dict):
        return None
    for key in keys:
        val = payload.get(key)
        if val:
            return str(val)
    data = payload.get("data")
    if isinstance(data, dict):
        return _pick(data, keys)
    return None


def ensure_token(*, force: bool = False) -> str:
    fixed = manual_token()
    key = device_key()
    # 配了设备密钥就用密钥，过期可以重新登录。只有没配密钥时才用手动 JWT。
    if fixed and not key:
        return fixed
    if not key and not fixed:
        raise RuntimeError("未配置 NEST_API_DEVICE_KEY 或 NEST_DEVICE_KEY")
    with _lock:
        cached = _access_token
        refresh = _refresh_token
    if cached and not force:
        return cached
    if key:
        return _login(key)
    return fixed


def nest_call(
    method: str,
    path: str,
    *,
    query: Optional[dict] = None,
    body: Optional[dict] = None,
    quick: bool = False,
) -> dict:
    """调用 Nest ``/xcx/api/v1`` 下的路径。失败时返回 ``ok: false``，不抛给工具层。"""
    try:
        token = ensure_token()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    url = _url(path, query)
    timeout = request_timeout(quick=quick)
    try:
        status, payload = _authed(method, url, body, token, timeout)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if status == 401 and device_key():
        _clear_tokens()
        try:
            token = ensure_token(force=True)
            status, payload = _authed(method, url, body, token, timeout)
        except Exception as exc:
            return {"ok": False, "status": 401, "error": str(exc)}
    if status not in (200, 201):
        return {"ok": False, "status": status, "error": error_message(payload, status)}
    return {"ok": True, "status": status, "data": unwrap_data(payload)}


def _authed(method: str, url: str, body: Optional[dict], token: str, timeout: int):
    return _http_json(
        url,
        method=method,
        body=body,
        headers={"Authorization": f"Bearer {token}"},
        timeout=timeout,
    )


def _url(path: str, query: Optional[dict]) -> str:
    base = resolve_nest_api_base().rstrip("/")
    rel = path if path.startswith("/") else f"/{path}"
    url = f"{base}{rel}"
    if not query:
        return url
    pairs = {
        key: value
        for key, value in query.items()
        if value is not None and value != ""
    }
    if not pairs:
        return url
    return f"{url}?{urlencode(pairs)}"


def assistant_query(assistant_key: Optional[str] = None, socket_id: Optional[str] = None) -> dict:
    """没传 assistantKey 时用本机配置的那一个。"""
    query: dict[str, str] = {}
    key = (assistant_key or "").strip() or default_assistant_key()
    if key:
        query["assistantKey"] = key
    sid = (socket_id or "").strip()
    if sid:
        query["socketId"] = sid
    return query


def records_query(
    *,
    page: Optional[int] = None,
    page_size: Optional[int] = None,
    assistant_key: Optional[str] = None,
    order_no: Optional[str] = None,
    shop_name: Optional[str] = None,
    express: Optional[str] = None,
    order_status: Optional[str] = None,
    print_status: Optional[str] = None,
    goods_keyword: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict:
    """已发货库的查询参数。日期用 Nest 实际识别的 shippingDateStart / shippingDateEnd。"""
    query: dict[str, Any] = {
        "page": page or 1,
        "pageSize": page_size or 10,
        "assistantKey": (assistant_key or "").strip(),
        "orderNo": (order_no or "").strip(),
        "shopName": (shop_name or "").strip(),
        "express": (express or "").strip(),
        "orderStatus": (order_status or "").strip(),
        "printStatus": (print_status or "").strip(),
        "goodsKeyword": (goods_keyword or "").strip(),
    }
    start = (start_date or "").strip()
    end = (end_date or "").strip()
    if start:
        query["shippingDateStart"] = start
    if end:
        query["shippingDateEnd"] = end
    return query


def auth_status() -> dict:
    info: dict[str, Any] = {
        "baseUrl": resolve_nest_api_base(),
        "authMode": "device_key" if device_key() else ("manual_token" if manual_token() else "none"),
        "assistantKey": default_assistant_key(),
    }
    if info["authMode"] == "none":
        info["ok"] = False
        info["error"] = "未配置 NEST_API_DEVICE_KEY 或 NEST_DEVICE_KEY"
        return info
    probed = nest_call("GET", "/assistant/pinduoduo/connections", quick=True)
    info["ok"] = probed.get("ok") is True
    if info["ok"]:
        info["status"] = "ok"
        info["message"] = "鉴权有效，可访问 Nest"
    else:
        info["status"] = "unauthorized" if probed.get("status") == 401 else "error"
        info["error"] = probed.get("error")
    return info


def register_nest_tools(mcp) -> None:
    """注册原 nest-cursor 的工具。名字保持不变，参数用下划线。"""

    @mcp.tool(name="auth_status", structured_output=False)
    async def auth_status_tool() -> str:
        """查看访问 Nest 的鉴权是否有效。用的是 NEST_API_DEVICE_KEY，没有则用 NEST_DEVICE_KEY。"""
        data = await asyncio.to_thread(auth_status)
        return _dumps(data)

    @mcp.tool(name="list_online_assistants", structured_output=False)
    async def list_online_assistants_tool() -> str:
        """查看当前连在 Nest 上的如意助手，含 assistantKey 和 socketId。"""
        data = await asyncio.to_thread(
            nest_call, "GET", "/assistant/pinduoduo/connections", quick=True,
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_audit_pending", structured_output=False)
    async def pdd_erp_audit_pending_tool(
        assistant_key: str = "",
        socket_id: str = "",
        scroll_max_steps: int = 0,
        scroll_pause_ms: int = 0,
    ) -> str:
        """经 Nest 让在线助手拉取拼多多 ERP 待审核订单。不传 assistant_key 时用本机的。"""
        body: dict[str, Any] = {}
        if scroll_max_steps:
            body["scroll_max_steps"] = scroll_max_steps
        if scroll_pause_ms:
            body["scroll_pause_ms"] = scroll_pause_ms
        data = await asyncio.to_thread(
            nest_call,
            "POST",
            "/assistant/pinduoduo/erp-audit/pending",
            query=assistant_query(assistant_key, socket_id),
            body=body,
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_audit_submit", structured_output=False)
    async def pdd_erp_audit_submit_tool(
        order_nos: list[str],
        assistant_key: str = "",
        socket_id: str = "",
        scroll_max_steps: int = 0,
        scroll_pause_ms: int = 0,
    ) -> str:
        """经 Nest 提交拼多多 ERP 审核。order_nos 是平台订单号列表。这是真实审核。"""
        nos = [str(item).strip() for item in (order_nos or []) if str(item).strip()]
        if not nos:
            return _dumps({"ok": False, "error": "order_nos 不能为空"})
        body: dict[str, Any] = {"order_nos": nos}
        if scroll_max_steps:
            body["scroll_max_steps"] = scroll_max_steps
        if scroll_pause_ms:
            body["scroll_pause_ms"] = scroll_pause_ms
        data = await asyncio.to_thread(
            nest_call,
            "POST",
            "/assistant/pinduoduo/erp-audit/submit",
            query=assistant_query(assistant_key, socket_id),
            body=body,
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_audit_today", structured_output=False)
    async def pdd_erp_audit_today_tool(assistant_key: str = "", socket_id: str = "") -> str:
        """经 Nest 查询今日已审核订单。读助手本地记录，不打开页面。"""
        data = await asyncio.to_thread(
            nest_call,
            "GET",
            "/assistant/pinduoduo/erp-audit/today",
            query=assistant_query(assistant_key, socket_id),
            quick=True,
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_today_printed", structured_output=False)
    async def pdd_erp_today_printed_tool(assistant_key: str = "", socket_id: str = "") -> str:
        """经 Nest 让助手查询今日已打印快递单，并同步进 Nest。"""
        data = await asyncio.to_thread(
            nest_call,
            "POST",
            "/assistant/pinduoduo/erp-delivered/today-printed-query",
            query=assistant_query(assistant_key, socket_id),
            body={},
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_delivering_pending_list", structured_output=False)
    async def pdd_erp_delivering_pending_list_tool(
        assistant_key: str = "",
        socket_id: str = "",
    ) -> str:
        """经 Nest 让助手打开待发货页抓实时列表。不入库。"""
        data = await asyncio.to_thread(
            nest_call,
            "POST",
            "/assistant/pinduoduo/erp-delivering/pending-list",
            query=assistant_query(assistant_key, socket_id),
            body={},
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_delivering_print_ship", structured_output=False)
    async def pdd_erp_delivering_print_ship_tool(
        assistant_key: str = "",
        socket_id: str = "",
    ) -> str:
        """经 Nest 让助手对待发货订单打印并发货。这是真实发货，先确认再调用。"""
        data = await asyncio.to_thread(
            nest_call,
            "POST",
            "/assistant/pinduoduo/erp-delivering/print-ship",
            query=assistant_query(assistant_key, socket_id),
            body={},
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_presell_collect", structured_output=False)
    async def pdd_erp_presell_collect_tool(
        assistant_key: str = "",
        socket_id: str = "",
        auto_scroll: bool = False,
        scroll_step: int = 0,
        scroll_pause_ms: int = 0,
    ) -> str:
        """经 Nest 让助手采集预售订单。耗时可能到几分钟。"""
        body: dict[str, Any] = {}
        if auto_scroll:
            body["auto_scroll"] = True
        if scroll_step:
            body["scroll_step"] = scroll_step
        if scroll_pause_ms:
            body["scroll_pause_ms"] = scroll_pause_ms
        data = await asyncio.to_thread(
            nest_call,
            "POST",
            "/assistant/pinduoduo/erp-order/presell-collect",
            query=assistant_query(assistant_key, socket_id),
            body=body,
        )
        return _dumps(data)

    @mcp.tool(name="pdd_erp_delivered_records", structured_output=False)
    async def pdd_erp_delivered_records_tool(
        page: int = 1,
        page_size: int = 10,
        assistant_key: str = "",
        order_no: str = "",
        shop_name: str = "",
        express: str = "",
        order_status: str = "",
        print_status: str = "",
        goods_keyword: str = "",
        start_date: str = "",
        end_date: str = "",
    ) -> str:
        """查询 Nest 已发货库里的快递单，支持日期、店铺、订单号筛选。这是库里的历史数据，不是当场抓页面。"""
        size = page_size if 1 <= int(page_size or 10) <= 100 else 10
        data = await asyncio.to_thread(
            nest_call,
            "GET",
            "/assistant/pinduoduo/erp-delivered/today-printed-records",
            query=records_query(
                page=page or 1,
                page_size=size,
                assistant_key=assistant_key,
                order_no=order_no,
                shop_name=shop_name,
                express=express,
                order_status=order_status,
                print_status=print_status,
                goods_keyword=goods_keyword,
                start_date=start_date,
                end_date=end_date,
            ),
            quick=True,
        )
        return _dumps(data)
