"""
飞书 Webhook 渠道

封装 qudao_notify / notify.send_sync_notification，提供统一的 Webhook 卡片通知接口。
"""
from __future__ import annotations

from notify.event import NotifyEvent, NotifyLevel
from utils.logger import get_logger

logger = get_logger("NotifyFeishuWebhook")

_LEVEL_TEMPLATE = {
    NotifyLevel.INFO: "blue",
    NotifyLevel.SUCCESS: "green",
    NotifyLevel.WARNING: "orange",
    NotifyLevel.ERROR: "red",
    NotifyLevel.URGENT: "red",
}


def send(event: NotifyEvent) -> bool:
    """通过飞书 Webhook 渠道发送卡片通知。"""
    try:
        from tools.feishu.webhook.qudao_notify import (
            get_custom_bot_keyword,
            get_login_webhook_url,
            get_webhook_url,
        )
        from tools.feishu.webhook.notify import send_sync_notification
    except ImportError:
        logger.error("无法导入 qudao_notify，请检查依赖")
        return False

    is_login_qr = (
        event.level == NotifyLevel.URGENT
        or (event.extra or {}).get('kind') == 'login_qr'
    )
    if is_login_qr:
        webhook_url = get_login_webhook_url(event.source)
    else:
        webhook_url = get_webhook_url(event.source)

    if not webhook_url:
        logger.debug("来源 '%s' 未配置 Webhook URL，跳过通知", event.source)
        return False

    template = _LEVEL_TEMPLATE.get(event.level, "blue")
    card_type = 'login_urgent' if is_login_qr else 'task_report'
    at_open_ids = (event.extra or {}).get('at_open_ids') or None

    result = send_sync_notification(
        webhook_url=webhook_url,
        system_title=event.title,
        description=event.description,
        link_url=event.link_url,
        link_text=event.link_text,
        image_base64=event.image_base64,
        header_template=template,
        custom_bot_keyword=get_custom_bot_keyword(event.source),
        urgent=is_login_qr,
        card_type=card_type,
        at_open_ids=at_open_ids,
    )
    return result is not None and result.get("ok", False)
