"""拼多多 MMS 页面被重定向至登录时的统一处理（飞书加急提醒 + Webhook 二维码）。"""
from __future__ import annotations

from typing import Any, Dict, Optional

from playwright.sync_api import Page

from utils.logger import get_logger

logger = get_logger('PinduoduoLoginIntercept')


def handle_pdd_login_intercept(
    page: Page,
    *,
    title: str,
    link_url: str,
    link_text: str,
    success_message_with_qr: Optional[str] = None,
    success_message_no_qr: Optional[str] = None,
    force_notify: bool = False,
) -> Dict[str, Any]:
    """
    当前已在登录页（调用方应先判断 URL 含 login）。

    Returns:
        intercepted=True，含 qrcode 或 None。
    """
    from spider.pinduoduo.client import PinduoduoClient

    pd_client = PinduoduoClient(page=page)
    qr_data = pd_client.show_login_qrcode(skip_initial_navigation=True)

    if qr_data == 'ALREADY_LOGGED_IN':
        return {
            'success': False,
            'intercepted': False,
            'logged_in': True,
            'message': '已使用账号登录，请再操作一次',
            'qrcode': None,
            'page_url': page.url,
        }

    if isinstance(qr_data, dict) and qr_data.get('account_login_error'):
        return {
            'success': False,
            'intercepted': True,
            'message': qr_data['account_login_error'],
            'qrcode': None,
            'page_url': page.url,
        }

    if qr_data and qr_data != 'ALREADY_LOGGED_IN':
        try:
            from notify import login_qr_alert
            login_qr_alert(
                'pinduoduo',
                title=title,
                description='需要登录拼多多商家后台，请尽快扫码。',
                link_url=link_url,
                link_text=link_text,
                image_base64=qr_data,
                force=force_notify,
            )
            logger.info('已发送拼多多登录加急通知（含二维码）')
        except Exception as ex:
            logger.warning('飞书登录加急通知发送失败: %s', ex, exc_info=True)

        msg = success_message_with_qr or (
            '打开页面时被要求登录，请用拼多多 APP 扫码；二维码已返回前端展示，并已尝试飞书加急提醒。'
        )
        return {
            'success': False,
            'intercepted': True,
            'message': msg,
            'qrcode': qr_data,
            'page_url': page.url,
        }

    try:
        from notify import login_qr_alert
        login_qr_alert(
            'pinduoduo',
            title=title,
            description='已跳转登录页但未成功截取二维码，请在 Web 界面点击「重新登录」。',
            link_url=link_url,
            link_text=link_text,
            image_base64=None,
            force=force_notify,
        )
    except Exception as ex:
        logger.warning('飞书登录加急通知（无二维码）发送失败: %s', ex)

    msg = success_message_no_qr or (
        '已跳转登录页但未成功截取二维码，请在本页点击「重新登录」完成扫码后再试。'
    )
    return {
        'success': False,
        'intercepted': True,
        'message': msg,
        'qrcode': None,
        'page_url': page.url,
    }


def maybe_login_response(
    page: Page,
    *,
    title: str,
    link_url: str,
    link_text: str,
) -> Optional[Dict[str, Any]]:
    """若当前 URL 含 login 则返回拦截响应，否则返回 None。"""
    cur = (page.url or '').lower()
    if 'login' not in cur:
        return None
    return handle_pdd_login_intercept(
        page,
        title=title,
        link_url=link_url,
        link_text=link_text,
    )
