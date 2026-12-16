"""系统助手可逆写的**撤销**（第 477 批）。

## 为什么要有它

助手能自动做三类可逆写：标"已处理"、确认/排除训练样本、写回复。
这些操作改的是同一个 `Feedback` 的几个字段，改错了**没有退路** ——
只能人工去反馈页改回去，而改回去之后审计里只留两条互不相干的操作，
看不出"第二条是在撤销第一条"。

所以执行写操作时（`actions.execute()`）顺手落一条 `OpsActionUndo`：
**改之前的字段值 + 10 分钟有效期**。撤销就是按凭据把字段写回原值，
然后凭据标记为已消费（一次性）。

## 三条边界

1. **只对可逆写发凭据**：删除反馈不可逆，走 `OpsPendingWrite` 二次确认那条路，
   本模块不碰它（`before_state` 里也没有"把删掉的记录变回来"的能力）；
2. **一次性**：撤销成功即落 `consumed_at`，再点得到"已经撤销过"，
   而不是把状态按旧快照写成第三次的样子 —— 那会把中间的人工改动冲掉；
3. **过期即失效**：10 分钟足够"发现按错了"，也短到不会让人以为它是版本回退。
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

#: 撤销窗口（秒）。10 分钟：够发现按错，又不会长到让人当成"版本回退"。
UNDO_TTL_SECONDS = 600

#: 快照里留哪些字段。**刻意只有状态类字段**：`admin_reply` 是管理员自己写的文字，
#: 撤销必须能还原它；其余（症状、图片、农户隐私）一律不进快照。
SNAPSHOT_FIELDS = ('status', 'verify_status', 'admin_reply', 'admin_reply_en', 'handled_at')


def capture(*, user, action: str, feedback, before: dict, target: str = '') -> dict | None:
    """落一条撤销凭据，返回给前端用的摘要（`{id, expires_at, label}`）。

    失败**不影响**主线（写操作已经成功）：观测/补偿类写入失败只记日志 ——
    与 `orchestrator._respond` 里落库失败的处理同理。
    """
    if user is None:
        return None
    try:
        from ...models_assistant_ops import OpsActionUndo

        entry = OpsActionUndo.objects.create(
            user=user,
            action=action,
            target_type='feedback',
            target_id=feedback.pk,
            target_repr=target[:200],
            before_state={
                'status': before.get('status'),
                'verify_status': before.get('verify_status'),
                #: 快照里的 `admin_reply` 是**当前正文**（不是长度）——
                #: 撤销要能把回复改回原样，长度不够用
                'admin_reply': before.get('admin_reply', ''),
                'admin_reply_en': before.get('admin_reply_en', ''),
                'handled_at': before.get('handled_at') or '',
            },
            expires_at=timezone.now() + timedelta(seconds=UNDO_TTL_SECONDS),
        )
    except Exception:  # noqa: BLE001
        logger.exception('系统助手撤销凭据落库失败 action=%s feedback=%s', action, feedback.pk)
        return None

    return {
        'id': entry.pk,
        'action': action,
        'label': f'撤销「{target or ("反馈 #%s" % feedback.pk)}」这次改动',
        'expires_at': entry.expires_at.isoformat(),
        'ttl_seconds': UNDO_TTL_SECONDS,
    }


def undo(entry, *, user) -> tuple[bool, str]:
    """按凭据把字段写回原值。返回 `(是否成功, 人读说明)`。"""
    from ...models import Feedback

    if entry.consumed_at is not None:
        return False, '这条改动已经撤销过了'
    if entry.expires_at <= timezone.now():
        return False, '撤销窗口已过（10 分钟），请到「意见反馈」里手动改回'

    feedback = Feedback.objects.filter(pk=entry.target_id).first()
    if feedback is None:
        return False, '这条反馈已经不存在了（可能被删除），无法撤销'

    state = entry.before_state or {}
    feedback.status = state.get('status') or feedback.status
    feedback.verify_status = state.get('verify_status') or feedback.verify_status
    feedback.admin_reply = state.get('admin_reply') or ''
    feedback.admin_reply_en = state.get('admin_reply_en') or ''
    handled_at = state.get('handled_at')
    if handled_at:
        from django.utils.dateparse import parse_datetime

        feedback.handled_at = parse_datetime(handled_at) or None
    else:
        feedback.handled_at = None
    feedback.save(update_fields=[
        'status', 'verify_status', 'admin_reply', 'admin_reply_en', 'handled_at',
    ])

    entry.consumed_at = timezone.now()
    entry.undone_by = user
    entry.save(update_fields=['consumed_at', 'undone_by'])

    try:
        from ...audit import log_admin_action

        log_admin_action(
            user, 'feedback.verify_sample',
            target_type='feedback', target_id=entry.target_id,
            target_repr=entry.target_repr or f'反馈 #{entry.target_id}',
            detail=f'撤销系统助手的「{entry.action}」（撤销凭据 #{entry.pk}）',
        )
    except Exception:  # noqa: BLE001 —— 审计写不进去不该让撤销失败
        logger.exception('撤销审计写失败 undos=%s', entry.pk)

    return True, '已撤销，字段已恢复为改动前的值'
