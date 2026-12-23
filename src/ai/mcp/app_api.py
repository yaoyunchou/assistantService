"""进程内调用本应用已经注册的 HTTP 接口。

不发网络请求，也不接受带主机名的地址。订单列表等业务接口只要注册在
``/api/*`` 上，就会出现在清单里并可以被调用。
"""
from __future__ import annotations

import inspect
from typing import Any, Optional

from werkzeug.exceptions import MethodNotAllowed, NotFound

MAX_BODY_CHARS = 400_000
_SKIP_METHODS = frozenset({"HEAD", "OPTIONS"})


def _first_line(text: Optional[str]) -> str:
    if not text:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def _is_app_api_path(path: str) -> bool:
    return path == "/health" or path.startswith("/api/")


def list_app_apis(app) -> dict:
    """列出本应用的 ``/api/*`` 与 ``/health``。"""
    grouped: dict[str, dict] = {}
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        path = rule.rule
        if not _is_app_api_path(path):
            continue
        methods = sorted(m for m in (rule.methods or set()) if m not in _SKIP_METHODS)
        if not methods:
            continue
        item = grouped.setdefault(path, {"path": path, "methods": [], "summary": ""})
        for method in methods:
            if method not in item["methods"]:
                item["methods"].append(method)
        view = app.view_functions.get(rule.endpoint)
        summary = _first_line(inspect.getdoc(view))
        if summary and summary not in item["summary"]:
            item["summary"] = f"{item['summary']}；{summary}".strip("；")
    apis = sorted(grouped.values(), key=lambda row: row["path"])
    for row in apis:
        row["methods"] = sorted(row["methods"])
    return {"ok": True, "count": len(apis), "apis": apis}


def _normalize_path(path: str) -> tuple[str, Optional[str]]:
    raw = (path or "").strip()
    if not raw:
        raise ValueError("path 不能为空")
    if "://" in raw or raw.startswith("//") or "\\" in raw:
        raise ValueError("只接受本应用路径，不接受主机名或外链")
    if not raw.startswith("/"):
        raw = "/" + raw
    path_only, _, query = raw.partition("?")
    if len(path_only) > 1:
        path_only = path_only.rstrip("/")
    if not _is_app_api_path(path_only):
        raise ValueError("只允许调用本应用的 /api/* 与 /health")
    return path_only, (query or None)


def call_app_api(
    app,
    method: str,
    path: str,
    query: Optional[dict] = None,
    json_body: Any = None,
    max_chars: int = MAX_BODY_CHARS,
) -> dict:
    """匹配已注册路由后，用测试客户端在进程内调用。"""
    http_method = (method or "").strip().upper()
    if http_method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        return {"ok": False, "error": f"不支持的方法: {method}"}
    try:
        path_only, inline_query = _normalize_path(path)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if query is not None and not isinstance(query, dict):
        return {"ok": False, "error": "query 必须是对象"}

    adapter = app.url_map.bind("")
    try:
        adapter.match(path_only, method=http_method)
    except MethodNotAllowed as exc:
        allowed = sorted(m for m in (exc.valid_methods or []) if m not in _SKIP_METHODS)
        return {
            "ok": False,
            "error": f"{http_method} {path_only} 方法不允许",
            "allowed_methods": allowed,
        }
    except NotFound:
        return {"ok": False, "error": f"未注册的路径: {http_method} {path_only}"}

    query_string = query if query else None
    if query_string is None and inline_query:
        query_string = inline_query

    kwargs: dict[str, Any] = {"query_string": query_string}
    if json_body is not None and http_method != "GET":
        kwargs["json"] = json_body

    try:
        response = app.test_client().open(path_only, method=http_method, **kwargs)
        text = response.get_data(as_text=True)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    truncated = len(text) > max_chars
    body = text[:max_chars] if truncated else text
    return {
        "ok": 200 <= response.status_code < 300,
        "status": response.status_code,
        "path": path_only,
        "method": http_method,
        "body": body,
        "truncated": truncated,
        "total_chars": len(text),
    }
