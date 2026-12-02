"""管理端「认证事件」查询接口（第 509 批）

安全评估要求"注册/登录事件可追溯"。数据由 `auth_events.record()` 在登录、注册、
锁定时写入；这里只提供**只读**查询 —— 认证日志不可改、不可删（连管理员也不行），
否则就失去审计意义。
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models_auth_event import AuthEvent
from .views_detections_admin import _reject_non_user_admin


class AuthEventPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


class AdminAuthEventListView(APIView):
    """`GET /api/admin/auth-events/` —— 认证事件列表（USER_ADMIN 能力）

    支持参数：
      `event`      事件类型（register / login_ok / login_fail / login_locked /
                   password_change / password_reset）
      `search`     账号名包含
      `date_from`  / `date_to`   `YYYY-MM-DD`
      `ordering`   `-created_at`（默认）或 `created_at`

    **只读**：不提供 PUT/PATCH/DELETE —— 审计日志一旦可改就没有证明力。
    """

    def get(self, request):
        denied = _reject_non_user_admin(request, '查看认证事件')
        if denied:
            return denied

        queryset = AuthEvent.objects.all()

        event = (request.query_params.get('event') or '').strip()
        if event:
            queryset = queryset.filter(event=event)

        search = (request.query_params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(username__icontains=search)

        date_from = (request.query_params.get('date_from') or '').strip()
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)

        date_to = (request.query_params.get('date_to') or '').strip()
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        if (request.query_params.get('ordering') or '').strip() == 'created_at':
            queryset = queryset.order_by('created_at', 'id')
        else:
            queryset = queryset.order_by('-created_at', '-id')

        paginator = AuthEventPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        rows = [{
            'id': row.id,
            'event': row.event,
            'event_label': row.get_event_display(),
            'username': row.username,
            'user_id': row.user_id,
            'ip': row.ip or '',
            'user_agent': row.user_agent,
            'device_id': row.device_id,
            'detail': row.detail,
            'created_at': row.created_at.isoformat() if row.created_at else None,
        } for row in page]

        return Response({
            'count': paginator.page.paginator.count,
            'total_pages': paginator.page.paginator.num_pages,
            'current_page': paginator.page.number,
            'results': rows,
        }, status=status.HTTP_200_OK)
