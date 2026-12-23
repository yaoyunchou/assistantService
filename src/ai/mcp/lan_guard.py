"""局域网地址判断。只看 TCP 对端，不看转发头。"""
from __future__ import annotations

import ipaddress

_PRIVATE_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)


def is_lan_address(ip: str) -> bool:
    """回环或私网地址返回 True。公网、链路本地、空值返回 False。"""
    host = (ip or "").strip()
    if not host:
        return False
    host = host.split("%", 1)[0]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    if addr.is_loopback:
        return True
    return any(addr in net for net in _PRIVATE_NETS)


def client_host_allowed(scope: dict) -> bool:
    """只认连接对端。带了 X-Forwarded-For 也不改变结果。"""
    client = scope.get("client") if scope else None
    if not client:
        return False
    return is_lan_address(str(client[0]))


class LanOnlyMiddleware:
    """拒绝非局域网客户端。纯 ASGI，不拆流式响应。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        if client_host_allowed(scope):
            await self.app(scope, receive, send)
            return
        body = '{"error":"仅局域网可访问"}'.encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 403,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body})
