"""
Spider模块
包含浏览器池管理和物流查询相关功能
"""

__all__ = [
    'BrowserPool',
    'BrowserTimeoutError',
    'query_with_retry',
    'batch_query_waybill_numbers',
    'get_logistics_info',
]


def __getattr__(name: str):
    if name in ('BrowserPool', 'BrowserTimeoutError'):
        from .query_manager import BrowserPool, BrowserTimeoutError
        return BrowserPool if name == 'BrowserPool' else BrowserTimeoutError
    if name in ('query_with_retry', 'batch_query_waybill_numbers'):
        from .logistics_service import query_with_retry, batch_query_waybill_numbers
        return query_with_retry if name == 'query_with_retry' else batch_query_waybill_numbers
    if name == 'get_logistics_info':
        from .logistics_query import get_logistics_info
        return get_logistics_info
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
