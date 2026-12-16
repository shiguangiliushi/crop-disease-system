"""运维待办聚合（第 574 批）

================================================================================
为什么需要它
================================================================================
"有没有事要做"这件事，此前分散在四个页面：

  · 待审帖子        → /admin/content?tab=posts
  · 待处理反馈      → /admin/feedback（侧栏角标只在意见反馈这一项上）
  · 待处理举报      → /admin/review
  · 备份 / 快照过期 → /admin/health（要滚到很下面才看得到红条）

于是出现两种极端：要么每天逐页翻一遍，要么谁都不看、等出事。
这个接口把"该做的事"汇总成一份带链接的清单，前端据此做角标与待办页。

================================================================================
权限口径：**按模块发条目**，不是整份接口全给或全不给
================================================================================
同一个"待办"页面，编辑员只该看到自己被授权的模块里有几条要处理；
运维类（备份/快照）只该给全权管理员 —— 它暴露部署细节。

因此每条目在返回前都过一遍 `can_see`：
  · posts_pending    → 论坛模块；
  · feedback_pending → 意见反馈模块；
  · reports_pending  → 内容审核模块；
  · backup_stale / snapshot_gap → 仅全权管理员。
无权限的条目**根本不出现**（不是返回 0），避免"看得见但点进去 403"。
"""

import logging
from datetime import timedelta
from pathlib import Path

from django.utils import timezone
from rest_framework.response import Response
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from .capabilities import (
    CAP_CONTENT,
    MODULE_FEEDBACK,
    MODULE_FORUM,
    MODULE_REVIEW,
    has_capability,
    has_content_module,
    is_full_admin,
)

logger = logging.getLogger(__name__)

#: 冷静期剩余天数 ≤ 这个值时提醒"即将到期"
DELETION_DUE_DAYS = 3
#: 本地备份超过这么多小时没更新 → 告警（与 check_alerts 默认一致）
BACKUP_STALE_HOURS = 36
#: 健康快照缺失超过这么多天 → 告警
SNAPSHOT_GAP_DAYS = 2


def _newest_backup_age_hours() -> float | None:
    """最新一份本地备份距今多少小时；没有备份返回 None。"""
    from . import backup_utils as bu

    root = bu.backup_root()
    if not root or not Path(root).is_dir():
        return None
    entries = [p for p in Path(root).iterdir() if p.is_dir()]
    if not entries:
        return None
    newest = max(entries, key=lambda p: p.stat().st_mtime)
    age = timezone.now().timestamp() - newest.stat().st_mtime
    return round(age / 3600, 1)


def _snapshot_gap_days() -> int | None:
    """最近一条健康快照距今天多少天；没有快照返回 None。"""
    from .models_health import HealthSnapshot

    latest = HealthSnapshot.objects.order_by('-snapshot_date').first()
    if latest is None:
        return None
    return (timezone.localdate() - latest.snapshot_date).days


def _content_items(user) -> list[dict]:
    """内容侧待办（按模块授权过滤）。"""
    from .models import Feedback
    from .models_report import Report
    from .models_forum import Post as ForumPost

    items = []

    if has_capability(user, CAP_CONTENT) and has_content_module(user, MODULE_FORUM):
        pending_posts = ForumPost.active.filter(status='pending').count()
        items.append({
            'key': 'posts_pending',
            'label': '待审帖子',
            'count': pending_posts,
            'severity': 'warning',
            'url': '/admin/content?tab=posts',
            'hint': '普通用户发帖先进待审队列，通过后才对他人可见',
        })

    if has_capability(user, CAP_CONTENT) and has_content_module(user, MODULE_FEEDBACK):
        pending_feedback = Feedback.objects.filter(status='pending').count()
        items.append({
            'key': 'feedback_pending',
            'label': '待处理反馈',
            'count': pending_feedback,
            'severity': 'warning',
            'url': '/admin/feedback?status=pending',
            'hint': '标记"已处理"必须填写回复内容',
        })

    if has_capability(user, CAP_CONTENT) and has_content_module(user, MODULE_REVIEW):
        pending_reports = Report.objects.filter(status='pending').count()
        items.append({
            'key': 'reports_pending',
            'label': '待处理举报',
            'count': pending_reports,
            'severity': 'danger',
            'url': '/admin/review',
            'hint': '举报涉及他人内容，处理后请写明处置结论',
        })

    # 冷静期账号：与用户管理相关，只给能进用户页的人（USER_ADMIN）
    if is_full_admin(user) or has_capability(user, 'USER_ADMIN'):
        from .models import CustomUser

        deadline = timezone.now() + timedelta(days=DELETION_DUE_DAYS)
        due = CustomUser.objects.filter(
            is_deleted=False,
            deletion_scheduled_for__isnull=False,
            deletion_scheduled_for__lte=deadline,
        ).count()
        items.append({
            'key': 'deletion_due',
            'label': f'注销即将到期（{DELETION_DUE_DAYS} 天内）',
            'count': due,
            'severity': 'warning',
            'url': '/admin/users?scope=pending_deletion',
            'hint': '到期会自动清除个人信息；要留住请点「取消注销」',
        })

    return items


def _ops_items(user) -> list[dict]:
    """运维侧待办（仅全权管理员）。"""
    if not is_full_admin(user):
        return []

    items = []
    backup_age = _newest_backup_age_hours()
    items.append({
        'key': 'backup_stale',
        'label': f'本地备份超过 {BACKUP_STALE_HOURS} 小时未更新',
        'count': 1 if (backup_age is None or backup_age > BACKUP_STALE_HOURS) else 0,
        'severity': 'danger',
        'url': '/admin/health',
        'hint': (f'最近一份备份 {backup_age} 小时前' if backup_age is not None
                 else '没有找到任何备份目录'),
    })

    gap = _snapshot_gap_days()
    items.append({
        'key': 'snapshot_gap',
        'label': f'健康快照缺失（>{SNAPSHOT_GAP_DAYS} 天）',
        'count': 1 if (gap is None or gap > SNAPSHOT_GAP_DAYS) else 0,
        'severity': 'warning',
        'url': '/admin/health',
        'hint': (f'最近一条快照 {gap} 天前' if gap is not None else '还没有任何健康快照'),
    })
    return items


class AdminTodoView(APIView):
    """`GET /api/admin/todo/` —— 该做的事汇总（第 574 批）。

    返回 `{total, items: [...]}`：`total` 是**待处理条数之和**，用作侧栏角标；
    `items` 只包含当前账号有权处理的条目（见模块级说明）。
    """

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
            # 这里不用 IsUserAdmin：编辑员也该看到"自己模块里有多少要处理"。
        # 每条目的可见性在 _content_items / _ops_items 里按模块判定。
        if not request.user or not request.user.is_authenticated:
            return Response({'detail': '请先登录'}, status=401)

        items = _content_items(request.user) + _ops_items(request.user)
        total = sum(item['count'] for item in items)
        # 只把"有东西要处理"的条目给前端，避免一堆 0 把角标和列表撑满
        visible = [item for item in items if item['count'] > 0]
        return Response({
            'total': total,
            'items': visible,
            'generated_at': timezone.now(),
        })
