"""识别质量指标接口（第 452 批；第 455 批复用 `api/quality.py` 的计算）。

计算逻辑在 `api/quality.weekly_metrics()` —— 系统助手的 `get_quality_metrics`
工具用的是**同一个函数**，避免"接口算一套、助手算一套"。
"""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .capabilities import is_full_admin
from .quality import weekly_metrics

NOTES = [
    '只统计真实用户（游客试用的识别不计入）。',
    '低置信率按**当前**阈值回看历史：阈值调整后，历史周的比例会随之变化。',
    '纠错率 = 用户点“识别错了”的识别类反馈 / 识别类反馈总数。',
]


class AdminQualityMetricsView(APIView):
    """`GET /api/admin/quality-metrics/?weeks=8`（仅全权管理员）。"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看识别质量指标'},
                            status=status.HTTP_403_FORBIDDEN)

        try:
            weeks = int(request.query_params.get('weeks') or 8)
        except (TypeError, ValueError):
            weeks = 8

        payload = weekly_metrics(weeks)
        payload['notes'] = NOTES
        return Response(payload)
