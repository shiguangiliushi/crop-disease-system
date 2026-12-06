"""
管理操作日志的读取接口（第 146 批）

    GET /api/admin/audit-logs/?action=user.suspend&actor=3&target_type=user&page=1&page_size=20

**仅全权管理员**（`is_full_admin`）可读：这张表会显示"谁在什么时候对谁做了什么"，
属于管理端的内部信息，内容编辑员不该看到别的管理员的操作记录。

为什么不给编辑员留一个"只看自己的"：日志的价值在于**对账**，
而只看得见自己那部分的话，对账时反而会得出错误结论（"没人删过"）。
"""
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import permissions, status
from drf_spectacular.types import OpenApiTypes  # 第 389 批
from drf_spectacular.utils import OpenApiResponse, extend_schema  # 第 389 批：OpenAPI 标注
from rest_framework.response import Response
from rest_framework.views import APIView

from .capabilities import is_full_admin
from .models_audit import AdminAuditLog
from .pagination import CustomPagination

User = get_user_model()


def _parse_date(raw):
    """
    把 `YYYY-MM-DD` 解析成 date；非法值返回 None（**忽略**，不让筛选条件把页面打成 500）

    ⚠️ 必须自己兜住异常：Django 的 `parse_date` 对**格式**不对的值返回 None，
    但对**取值越界**的值（如 `2026-13-45`）会直接抛 `ValueError: month must be in 1..12`
    —— 第一版没兜，于是地址栏上手拼一个日期就把接口打成了 500（测试抓到的）。
    "非法筛选值一律忽略"是管理端所有列表页的统一约定，这里也不能例外。
    """
    if not raw:
        return None
    try:
        return parse_date(str(raw).strip())
    except (ValueError, TypeError):
        return None


def _serialize(log):
    """一条日志的对外形状：`actor` 姓名优先用快照，账号被删也读得懂。"""
    return {
        'id': log.id,
        'actor': log.actor_id,
        # 快照优先：账号被删（actor 变成 null）时仍然读得懂
        'actor_name': log.actor_repr or (log.actor.username if log.actor else '系统'),
        'action': log.action,
        'action_display': log.get_action_display(),
        'target_type': log.target_type,
        'target_id': log.target_id,
        'target_name': log.target_repr,
        'detail': log.detail,
        'ip': log.ip,
        'created_at': log.created_at,
    }


def _filter_audit_logs(queryset, params):
    """操作日志的筛选（第 148 批的筛选 + 第 575 批抽出来给导出复用）。

    ⚠️ 所有筛选都是"非法值忽略"而非 400 —— 地址栏手拼参数是审计时的常态，
    报错会把人挡在门外；新增条件也必须遵守，否则页面会在拼错的参数上 500。
    """
    action = (params.get('action') or '').strip()
    if action:
        queryset = queryset.filter(action=action)

    actor = (params.get('actor') or '').strip()
    if actor.isdigit():
        queryset = queryset.filter(actor_id=int(actor))

    target_type = (params.get('target_type') or '').strip()
    if target_type:
        queryset = queryset.filter(target_type=target_type)

    # 收 `start` / `end` 两个 YYYY-MM-DD（含当天），审计最常见的问法是"上周谁停用过账号"
    start = _parse_date(params.get('start'))
    if start:
        queryset = queryset.filter(created_at__date__gte=start)
    end = _parse_date(params.get('end'))
    if end:
        queryset = queryset.filter(created_at__date__lte=end)

    search = (params.get('search') or '').strip()
    if search:
        from django.db.models import Q

        queryset = queryset.filter(
            Q(actor_repr__icontains=search) | Q(target_repr__icontains=search)
            | Q(detail__icontains=search)
        )
    return queryset


class AdminAuditLogListView(APIView):
    """管理操作日志列表（只读，仅全权管理员）"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 204: None},
    )
    def get(self, request):
        """按动作/操作人/对象类型/日期区间/关键字筛日志，分页返回。

        ⚠️ 所有筛选都是"非法值忽略"而非 400 —— 地址栏手拼参数是审计时的常态，
        报错会把人挡在门外。反过来说，新增筛选条件也必须遵守这条，否则这个
        页面会在某个拼错的参数上整体 500。
        """
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看操作日志'},
                            status=status.HTTP_403_FORBIDDEN)

        queryset = _filter_audit_logs(
            AdminAuditLog.objects.select_related('actor'), request.query_params)

        paginator = CustomPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        rows = [_serialize(log) for log in (page if page is not None else queryset)]
        if page is not None:
            return paginator.get_paginated_response(rows)
        return Response({'count': len(rows), 'results': rows})


class AdminAuditLogActionsView(APIView):
    """可选的动作清单（给前端下拉用；与模型里的 choices 保持单一来源）"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 204: None},
    )
    def get(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看操作日志'},
                            status=status.HTTP_403_FORBIDDEN)
        return Response([
            {'value': value, 'label': label} for value, label in AdminAuditLog.ACTION_CHOICES
        ])


class AdminAuditLogExportView(APIView):
    """按当前筛选导出操作日志 CSV（第 575 批）。

    `GET /api/admin/audit-logs/export/?action=&actor=&target_type=&start=&end=&search=`

    ⚠️ 筛选逻辑与列表**共用同一个 `_filter_audit_logs()`** —— 两处各写一套，
    迟早出现"页面 20 条、导出 300 条"。上限 5 万行（审计经常要全量，给宽一点），
    导出本身也写一条审计（`export`）。
    """

    permission_classes = [permissions.IsAuthenticated]
    MAX_ROWS = 50000

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        import csv
        import io

        from django.http import HttpResponse

        from .audit import log_admin_action

        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以导出操作日志'},
                            status=status.HTTP_403_FORBIDDEN)

        queryset = _filter_audit_logs(AdminAuditLog.objects.all(), request.query_params)
        queryset = queryset.order_by('-created_at')[: self.MAX_ROWS]

        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(['时间', '操作人', '动作', '动作说明', '对象类型', '对象', 'IP', '详情'])
        labels = dict(AdminAuditLog.ACTION_CHOICES)
        count = 0
        for log in queryset:
            writer.writerow([
                log.created_at.strftime('%Y-%m-%d %H:%M:%S') if log.created_at else '',
                log.actor_repr or '', log.action, labels.get(log.action, log.action),
                log.target_type or '', log.target_repr or '', log.ip or '', log.detail or '',
            ])
            count += 1

        log_admin_action(
            request.user, 'export', target=None,
            detail=f'导出操作日志 {count} 条（条件：{dict(request.query_params)}）',
            request=request,
        )
        stamp = timezone.localtime().strftime('%Y%m%d-%H%M')
        response = HttpResponse('\ufeff' + buffer.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="audit-logs-{stamp}.csv"'
        return response
