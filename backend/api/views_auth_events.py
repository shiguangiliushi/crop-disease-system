"""管理端「认证事件」查询接口（第 509 批）

安全评估要求"注册/登录事件可追溯"。数据由 `auth_events.record()` 在登录、注册、
锁定时写入；这里只提供**只读**查询 —— 认证日志不可改、不可删（连管理员也不行），
否则就失去审计意义。
"""
from __future__ import annotations

import csv
import io

from django.http import HttpResponse
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .audit import log_admin_action
from .models_auth_event import AuthEvent
from .views_detections_admin import _reject_non_user_admin


def _filtered(request):
    """按查询参数过滤（列表与 CSV 导出**共用**，两处口径必须一致）"""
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

    return queryset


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

        queryset = _filtered(request)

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


#: 单次导出上限 —— 认证事件是低频事件，一年也就几万行；设上限是为了避免
#: 一次性把整表拉进内存（审计日志只增不减，早晚会很大）。
EXPORT_MAX_ROWS = 50000


class AdminAuthEventExportView(APIView):
    """`GET /api/admin/auth-events/export/` —— 导出 CSV（USER_ADMIN 能力）

    为什么需要：备案/公安核查有时会要一份"留存记录清单"。手抄不现实，
    所以提供与列表**完全同口径**的导出（共用 `_filtered()`）。

    实现要点：
      · `utf-8-sig`：带 BOM，Excel 双击打开中文不乱码（不加 BOM 会变乱码，
        这是国内用户最常见的投诉）；
      · 上限 `EXPORT_MAX_ROWS` 行，超出部分截断并在末尾追加提示行；
      · 导出属于"读取他人个人信息"的动作，**记一条管理审计日志**（谁、何时、导出了多少）。
    """

    def get(self, request):
        denied = _reject_non_user_admin(request, '导出认证事件')
        if denied:
            return denied

        queryset = _filtered(request).order_by('-created_at', '-id')
        total = queryset.count()
        rows = queryset[:EXPORT_MAX_ROWS]

        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(['时间', '事件', '账号', '用户ID', '来源IP', '设备标识', '说明', 'User-Agent'])
        for row in rows:
            writer.writerow([
                row.created_at.strftime('%Y-%m-%d %H:%M:%S') if row.created_at else '',
                row.get_event_display(),
                row.username,
                row.user_id or '',
                row.ip or '',
                row.device_id,
                row.detail,
                row.user_agent,
            ])
        if total > EXPORT_MAX_ROWS:
            writer.writerow([f'（共 {total} 条，仅导出最近 {EXPORT_MAX_ROWS} 条）'])

        log_admin_action(
            request.user, 'export', target=None,
            detail=f'导出认证事件 {min(total, EXPORT_MAX_ROWS)} 条（共 {total} 条）',
            request=request,
        )

        response = HttpResponse(
            '﻿' + buffer.getvalue(),   # BOM：Excel 打开中文不乱码
            content_type='text/csv; charset=utf-8',
        )
        response['Content-Disposition'] = (
            'attachment; filename="auth-events-'
            + __import__('django').utils.timezone.localtime().strftime('%Y%m%d-%H%M')
            + '.csv"'
        )
        return response
