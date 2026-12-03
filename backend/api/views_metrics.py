"""`/api/metrics` —— Prometheus 抓取端点（第 529 批）

曝光范围：路由模板级的请求数/耗时/错误数，以及数据库大小、磁盘、media 文件数、
最近识别与登录失败数。**不含任何用户数据**（没有用户名、IP、URL 参数）。

访问控制：默认匿名可读（Prometheus 抓取通常不带凭证），但只要在环境变量里设了
`METRICS_TOKEN`，就必须带 `?token=xxx` 或 `Authorization: Bearer xxx` ——
生产上建议设置，避免指标被外部扫到（虽不敏感，但没必要裸奔）。
"""

import os

from django.http import HttpResponse
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import metrics


class MetricsView(APIView):
    """Prometheus 文本格式指标。"""

    permission_classes = [AllowAny]
    throttle_classes = []
    authentication_classes = []

    def get(self, request):
        expected = (os.environ.get('METRICS_TOKEN') or '').strip()
        if expected:
            provided = (
                request.query_params.get('token')
                or request.headers.get('Authorization', '').removeprefix('Bearer ').strip()
            )
            if provided != expected:
                return Response({'detail': '指标需要 METRICS_TOKEN'}, status=403)

        body = metrics.render_prometheus()
        # ⚠️ 必须用 Django 的 HttpResponse：DRF 的 Response 会把字符串当 JSON 值序列化，
        # 结果里全是 \" 转义，Prometheus 解析直接失败（本地实测踩过）。
        return HttpResponse(body, content_type='text/plain; version=0.0.4; charset=utf-8')
