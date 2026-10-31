"""
notify — 统一通知模块

系统中所有通知消息的唯一出口。
其他模块不应直接调用 FeishuMessageSender 或 qudao_notify，
统一通过本模块的接口发送。
"""
from __future__ import annotations

from typing import Optional

from notify.dedup import should_send_login_qr_webhook
from notify.event import NotifyChannel, NotifyEvent, NotifyLevel
from notify.filter import should_notify
from utils.logger import get_logger

logger = get_logger("Notify")

__all__ = [
    "notify",
    "login_alert",
    "login_qr_alert",
    "task_result",
    "custom",
    "NotifyEvent",
    "NotifyLevel",
    "NotifyChannel",
]


def notify(event: NotifyEvent) -> bool:
    """统一通知入口。"""
    if not should_notify(event):
        logger.info(
            "[notify] 已过滤 source=%s level=%s title=%s",
            event.source, event.level, event.title,
        )
        return True

    logger.info(
        "[notify] 发送 source=%s level=%s channel=%s title=%s",
        event.source, event.level, event.channel, event.title,
    )

    if event.channel == NotifyChannel.FEISHU_DM:
        from notify.channels import feishu_dm
        return feishu_dm.send(event)

    if event.channel == NotifyChannel.FEISHU_WEBHOOK:
        from notify.channels import feishu_webhook
        return feishu_webhook.send(event)

    logger.warning("[notify] 未知渠道: %s", event.channel)
    return False


def login_alert(source: str, *, user_id: Optional[str] = None) -> bool:
    """
    发送「需要重新登录」提醒（无二维码场景）。

    仅发私信，不发 Webhook，避免与 login_qr_alert 重复刷屏。
    """
    _source_name = _source_display(source)
    return notify(NotifyEvent(
        source=source,
        level=NotifyLevel.INFO,
        title=f"【需登录】{_source_name} · 登录状态已失效",
        description=f"检测到 **{_source_name}** 登录状态已失效，请在助手 Web 界面处理。",
        channel=NotifyChannel.FEISHU_DM,
        user_id=user_id,
    ))


def login_qr_alert(
    source: str,
    *,
    title: str,
    description: str = "",
    link_url: str = "",
    link_text: str = "前往登录",
    image_base64: Optional[str] = None,
    user_id: Optional[str] = None,
    force: bool = False,
    at_users: Optional[str] = None,
) -> bool:
    """
    发送登录扫码加急通知：1 条红色 Webhook（可含二维码）+ 1 条私信。

    Webhook 默认 15 分钟内同模块去重（NOTIFY_LOGIN_COOLDOWN_SEC）；force=True 跳过去重。
    at_users: 逗号分隔的工号或 open_id，用于 Webhook 群消息 @ 提及（如 01848 或 ou_xxx）。
    """
    from tools.feishu.contact_lookup import parse_mention_input, resolve_open_ids

    _source_name = _source_display(source)
    urgent_title = f"🚨【需扫码·加急】{title}"
    body = (description or "").strip() or f"需要登录 **{_source_name}**，请用 APP 扫描下方二维码。"
    if image_base64:
        body = f"**⏰ 请立即扫码登录，二维码约 2 分钟有效**\n\n{body}"

    if not (at_users and str(at_users).strip()):
        try:
            from config import Config
            at_users = (getattr(Config, 'FEISHU_WEBHOOK_AT_USERS', None) or '').strip() or None
        except Exception:
            at_users = None

    at_open_ids: list[str] = []
    unresolved_at: list[str] = []
    if at_users and str(at_users).strip():
        at_open_ids, unresolved_at = resolve_open_ids(parse_mention_input(at_users))
        if unresolved_at:
            logger.warning(
                "[notify] 登录加急 @ 用户未解析: %s",
                ', '.join(unresolved_at),
            )

    extra = {'kind': 'login_qr'}
    if at_open_ids:
        extra['at_open_ids'] = at_open_ids

    ok_webhook = False
    if should_send_login_qr_webhook(source, force=force):
        ok_webhook = notify(NotifyEvent(
            source=source,
            level=NotifyLevel.URGENT,
            title=urgent_title,
            description=body,
            channel=NotifyChannel.FEISHU_WEBHOOK,
            link_url=link_url,
            link_text=link_text,
            image_base64=image_base64,
            extra=extra,
        ))
    else:
        logger.info(
            "[notify] 登录二维码 Webhook 去重跳过 source=%s（仍发私信）",
            source,
        )

    ok_dm = notify(NotifyEvent(
        source=source,
        level=NotifyLevel.URGENT,
        title=urgent_title,
        description=body,
        channel=NotifyChannel.FEISHU_DM,
        user_id=user_id,
        link_url=link_url,
        link_text=link_text,
        extra=extra,
    ))

    return ok_webhook or ok_dm


def task_result(
    source: str,
    title: str,
    description: str,
    *,
    success: bool,
    link_url: str = "",
    link_text: str = "查看详情",
    image_base64: Optional[str] = None,
    notify_on_success: Optional[bool] = None,
) -> bool:
    """
    发送任务执行结果通知（Webhook 卡片）。

    默认 success=True 时不发 Webhook（减少噪音），失败仍发橙色 WARNING 卡片。
    """
    if success:
        enabled = notify_on_success
        if enabled is None:
            try:
                from config import Config
                enabled = bool(getattr(Config, 'NOTIFY_TASK_SUCCESS_WEBHOOK', False))
            except Exception:
                enabled = False
        if not enabled:
            logger.info(
                "[notify] 任务成功静默 Webhook source=%s title=%s",
                source, title,
            )
            return True

    level = NotifyLevel.SUCCESS if success else NotifyLevel.WARNING
    prefix = "✅" if success else "⚠️"
    return notify(NotifyEvent(
        source=source,
        level=level,
        title=f"{prefix} {title}",
        description=description,
        channel=NotifyChannel.FEISHU_WEBHOOK,
        link_url=link_url,
        link_text=link_text,
        image_base64=image_base64,
        extra={'kind': 'task_report'},
    ))


def custom(
    message: str,
    *,
    source: str = "system",
    user_id: Optional[str] = None,
    level: NotifyLevel = NotifyLevel.INFO,
) -> bool:
    """发送自定义文本私信。"""
    return notify(NotifyEvent(
        source=source,
        level=level,
        title=message,
        channel=NotifyChannel.FEISHU_DM,
        user_id=user_id,
    ))


_SOURCE_DISPLAY = {
    "pinduoduo": "拼多多助手",
    "goofish": "闲鱼助手",
    "antexiadan": "安特助手",
    "tu": "途强助手",
    "ali1688": "1688助手",
    "scheduler": "定时任务",
    "system": "系统",
}


def _source_display(source: str) -> str:
    return _SOURCE_DISPLAY.get(source, source)
