"""
认证事件的写入入口（第 509 批）
============================================================================

所有调用点都**不要**直接 `AuthEvent.objects.create(...)`，统一走 `record()`：

* 一处决定"拿哪些字段"（IP 口径、UA 截断、device 来源），避免各处写得不一样；
* 记录失败**绝不能影响主流程** —— 登录成功却被日志写失败搞成 500 是不可接受的，
  所以内部全部 try/except 并只记日志。

## 为什么不记录密码等敏感字段

`AuthEvent` 只存"谁、从哪、什么时候、结果如何"。请求体里的密码一律不落库
（连哈希都不落），与审计日志保持同一原则。
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: `X-Device-Id` 头（前端持久化 UUID）；没有时退化为请求体里的 `device`
DEVICE_HEADER = 'HTTP_X_DEVICE_ID'


def _device_id(request, data=None) -> str:
    raw = ''
    try:
        raw = (request.META.get(DEVICE_HEADER) or '').strip()
    except Exception:  # noqa: BLE001
        raw = ''
    if not raw and isinstance(data, dict):
        raw = str(data.get('device') or '').strip()
    return raw[:64]


def record(request, event: str, user=None, username: str = '', detail: str = '',
           data=None) -> None:
    """写一条认证事件；任何异常都吞掉（不影响登录/注册本身）。

    参数：
        request   当前请求（取 IP / UA / 设备标识）
        event     `AuthEvent.EVENT_CHOICES` 里的值
        user      成功时关联的用户（失败时可为 None）
        username  账号快照（失败时用请求体里的用户名）
        detail    补充说明，如失败原因码
        data      已解析的请求体（可选，用于取 `device`）
    """
    try:
        from .audit import _client_ip
        from .models_auth_event import AuthEvent

        snapshot = (username or '').strip()
        if not snapshot and user is not None:
            snapshot = getattr(user, 'username', '') or ''

        AuthEvent.objects.create(
            user=user if (user is not None and getattr(user, 'pk', None)) else None,
            username=snapshot[:150],
            event=event,
            ip=_client_ip(request),
            user_agent=(request.META.get('HTTP_USER_AGENT') or '')[:300],
            device_id=_device_id(request, data),
            detail=(detail or '')[:200],
        )
    except Exception:  # noqa: BLE001
        logger.exception('写认证事件失败 event=%s username=%s', event, username)
