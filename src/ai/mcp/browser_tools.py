"""操作现有 BrowserPool 里的那一个页面。不会自己启动浏览器。

``browser_request`` 在当前页面里发同源请求，用来调用页面自己的接口
（例如拼多多 ERP 的 ``/escort/order/list``）。这类接口没有单独的 Flask 路由。
"""
from __future__ import annotations

import json
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

_FETCH_JS = r"""
async (args) => {
  const init = {
    method: args.method,
    credentials: 'include',
    headers: args.headers || {},
  };
  if (args.body != null) {
    init.body = args.body;
  }
  const res = await fetch(args.url, init);
  const text = await res.text();
  const limit = args.maxChars || 400000;
  return {
    status: res.status,
    ok: res.ok,
    url: res.url,
    body: text.slice(0, limit),
    truncated: text.length > limit,
    totalChars: text.length,
  };
}
"""

_BLOCKED_HEADERS = frozenset({
    "cookie",
    "host",
    "content-length",
    "transfer-encoding",
    "connection",
})


def run_on_pool(pool, fn, timeout: float):
    if pool is None:
        return {"ok": False, "error": "浏览器池未初始化，不会另开浏览器"}
    try:
        result = pool.execute(fn, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(result, dict):
        return result
    return {"ok": True, "result": result}


def resolve_page_url(current_url: str, target: str) -> str:
    """相对路径拼到当前页面；绝对地址必须和当前页面同一主机。"""
    raw = (target or "").strip()
    if not raw:
        raise ValueError("url 不能为空")
    if "\\" in raw:
        raise ValueError("url 不合法")
    current = urlparse(current_url or "")
    if raw.startswith("/") and not raw.startswith("//"):
        if current.scheme not in {"http", "https"} or not current.netloc:
            raise ValueError("当前页面还没有打开站点，请先 browser_navigate")
        return urljoin(f"{current.scheme}://{current.netloc}", raw)
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("只接受当前页面的路径，或与当前页面同主机的地址")
    if not current.hostname or parsed.hostname.lower() != current.hostname.lower():
        raise ValueError(
            "只能请求当前页面所在站点的接口。"
            "获取拼多多订单列表时，请先 browser_navigate 到 "
            "https://mms.pinduoduo.com/erp/order/all ，再请求 /escort/order/list"
        )
    return raw


def _clean_headers(headers: Optional[dict]) -> dict:
    cleaned = {}
    for key, value in (headers or {}).items():
        name = str(key).strip()
        if not name or name.lower() in _BLOCKED_HEADERS:
            continue
        cleaned[name] = str(value)
    return cleaned


def browser_navigate(pool, url: str, timeout: float = 60) -> dict:
    target = (url or "").strip()
    if not target:
        return {"ok": False, "error": "url 不能为空"}

    def fn(page):
        page.goto(target, wait_until="domcontentloaded", timeout=int(timeout * 1000))
        title = ""
        try:
            title = page.title() or ""
        except Exception:
            title = ""
        return {"ok": True, "url": page.url, "title": title}

    return run_on_pool(pool, fn, timeout)


def browser_snapshot(pool, timeout: float = 30) -> dict:
    def fn(page):
        text = ""
        try:
            text = page.evaluate("() => (document.body && document.body.innerText) || ''") or ""
        except Exception as exc:  # noqa: BLE001
            text = f"(读取正文失败: {exc})"
        title = ""
        try:
            title = page.title() or ""
        except Exception:
            title = ""
        return {
            "ok": True,
            "url": page.url,
            "title": title,
            "text": text[:4000],
            "text_truncated": len(text) > 4000,
        }

    return run_on_pool(pool, fn, timeout)


def browser_screenshot(pool, full_page: bool = False, timeout: float = 30) -> dict:
    def fn(page):
        png = page.screenshot(full_page=bool(full_page), type="png")
        return {"ok": True, "png": png, "url": page.url}

    return run_on_pool(pool, fn, timeout)


def browser_click(pool, selector: str, timeout: float = 30) -> dict:
    if not (selector or "").strip():
        return {"ok": False, "error": "selector 不能为空"}

    def fn(page):
        page.click(selector, timeout=int(timeout * 1000))
        return {"ok": True, "selector": selector, "url": page.url}

    return run_on_pool(pool, fn, timeout)


def browser_fill(pool, selector: str, value: str, timeout: float = 30) -> dict:
    if not (selector or "").strip():
        return {"ok": False, "error": "selector 不能为空"}

    def fn(page):
        page.fill(selector, "" if value is None else str(value), timeout=int(timeout * 1000))
        return {"ok": True, "selector": selector}

    return run_on_pool(pool, fn, timeout)


def browser_press(pool, key: str, selector: str = "", timeout: float = 30) -> dict:
    if not (key or "").strip():
        return {"ok": False, "error": "key 不能为空"}

    def fn(page):
        if (selector or "").strip():
            page.press(selector, key, timeout=int(timeout * 1000))
        else:
            page.keyboard.press(key)
        return {"ok": True, "key": key, "selector": selector or ""}

    return run_on_pool(pool, fn, timeout)


def browser_evaluate(pool, script: str, timeout: float = 30) -> dict:
    if not (script or "").strip():
        return {"ok": False, "error": "script 不能为空"}

    def fn(page):
        value = page.evaluate(script)
        try:
            value = json.loads(json.dumps(value, ensure_ascii=False, default=str))
        except Exception:
            value = str(value)
        return {"ok": True, "value": value, "url": page.url}

    return run_on_pool(pool, fn, timeout)


def browser_get_text(pool, selector: str, timeout: float = 30) -> dict:
    if not (selector or "").strip():
        return {"ok": False, "error": "selector 不能为空"}

    def fn(page):
        text = page.inner_text(selector, timeout=int(timeout * 1000))
        return {"ok": True, "selector": selector, "text": text}

    return run_on_pool(pool, fn, timeout)


def browser_wait_for(pool, selector: str, timeout_ms: float = 30000) -> dict:
    if not (selector or "").strip():
        return {"ok": False, "error": "selector 不能为空"}
    wait_ms = int(timeout_ms or 30000)
    pool_timeout = max(wait_ms / 1000.0 + 10.0, 15.0)

    def fn(page):
        page.wait_for_selector(selector, timeout=wait_ms)
        return {"ok": True, "selector": selector}

    return run_on_pool(pool, fn, pool_timeout)


def browser_request(
    pool,
    url: str,
    method: str = "GET",
    json_body: Any = None,
    headers: Optional[dict] = None,
    timeout: float = 60,
    max_chars: int = 400_000,
) -> dict:
    """在当前页面里 fetch。用于订单列表等没有 Flask 封装的页面接口。"""
    http_method = (method or "GET").strip().upper()
    if http_method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        return {"ok": False, "error": f"不支持的方法: {method}"}
    if headers is not None and not isinstance(headers, dict):
        return {"ok": False, "error": "headers 必须是对象"}

    def fn(page):
        final_url = resolve_page_url(getattr(page, "url", "") or "", url)
        req_headers = _clean_headers(headers)
        body = None
        if json_body is not None and http_method != "GET":
            body = json.dumps(json_body, ensure_ascii=False)
            req_headers.setdefault("Content-Type", "application/json")
        result = page.evaluate(_FETCH_JS, {
            "url": final_url,
            "method": http_method,
            "headers": req_headers,
            "body": body,
            "maxChars": int(max_chars),
        })
        if not isinstance(result, dict):
            return {"ok": False, "error": "页面没有返回结果", "url": final_url}
        status = int(result.get("status") or 0)
        return {
            "ok": 200 <= status < 300,
            "status": status,
            "url": result.get("url") or final_url,
            "body": result.get("body") or "",
            "truncated": bool(result.get("truncated")),
            "total_chars": int(result.get("totalChars") or 0),
        }

    return run_on_pool(pool, fn, timeout)
