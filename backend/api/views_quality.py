"""识别质量指标（第 452 批）。

## 为什么单独一个接口

看板已经有"识别量"，但**量多不等于质量好**。模型退化通常先体现在三个比例上：

1. **未收录率** —— 识别出来了、但词库里没有对应词条（`pest_info` 为空）。
   界面上会显示英文类名 + 占位建议，用户看到的其实是"半成品结果"；
2. **低置信率** —— 置信度低于该类别阈值（第 450 批的 `ModelThreshold`）。
   这类结果没有丢，但应该被人复核；
3. **纠错率** —— 用户点"识别错了"的比例（来自识别类反馈）。

三个比例按周看趋势，才能回答"这个月比上个月差了吗"。

## 口径约定

- 只统计**真实用户**的识别（游客试用会把基数抬高，见第 439 批的 `real_users()`）；
- 周按**自然周（周一起）**切，最后一格是"本周（进行中）"；
- 低置信率用 `thresholds.threshold_for()` 现算（历史记录没有存阈值快照：
  阈值可能被调过，所以这个比例是"按**当前**阈值回看历史"的口径，注释里要写清楚）。
"""
from __future__ import annotations

import datetime as dt

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import thresholds
from .capabilities import is_full_admin
from .models import DetectionHistory, Feedback

#: 一次最多回看多少周（再长就没人看了，也会把查询拖慢）
MAX_WEEKS = 26


def _week_start(day: dt.date) -> dt.date:
    """所在自然周的周一。"""
    return day - dt.timedelta(days=day.weekday())


def _rate(part: int, total: int) -> float | None:
    """比例；分母为 0 时返回 None（前端显示「—」，不要显示 0%）。"""
    if not total:
        return None
    return round(part / total, 4)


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
        weeks = max(1, min(weeks, MAX_WEEKS))

        today = timezone.localdate()
        this_week = _week_start(today)
        #: 阈值只读一次；周内每行都要用（30 天几百行量级，够快）
        threshold_map = thresholds.thresholds()
        default_threshold = thresholds.default_min_confidence()

        rows = []
        for offset in range(weeks - 1, -1, -1):
            start = this_week - dt.timedelta(weeks=offset)
            end = start + dt.timedelta(days=6)
            start_dt = timezone.make_aware(dt.datetime.combine(start, dt.time.min))
            end_dt = timezone.make_aware(dt.datetime.combine(end, dt.time.max))

            detections = DetectionHistory.objects.real_users().filter(
                timestamp__gte=start_dt, timestamp__lte=end_dt,
            ).select_related('pest_info')

            total = unmatched = low_conf = 0
            for item in detections.only('confidence', 'pest_info'):
                total += 1
                if item.pest_info_id is None:
                    unmatched += 1
                    identifier = ''
                else:
                    identifier = getattr(item.pest_info, 'english_identifier', '') or ''
                threshold = threshold_map.get(identifier, default_threshold)
                value = float(item.confidence or 0)
                if value > 1:
                    value = value / 100.0
                if value < threshold:
                    low_conf += 1

            feedback = Feedback.objects.filter(
                category='recognition', timestamp__gte=start_dt, timestamp__lte=end_dt,
            )
            feedback_total = feedback.count()
            feedback_wrong = feedback.filter(is_correct=False).count()

            samples_confirmed = Feedback.objects.filter(
                category='recognition', is_correct=False, corrected_pest__isnull=False,
                verify_status='confirmed',
                timestamp__gte=start_dt, timestamp__lte=end_dt,
            ).count()

            rows.append({
                'start': start.isoformat(),
                'end': end.isoformat(),
                'is_current': offset == 0,
                'detections': total,
                'unmatched': unmatched,
                'unmatched_rate': _rate(unmatched, total),
                'low_confidence': low_conf,
                'low_confidence_rate': _rate(low_conf, total),
                'feedback': feedback_total,
                'feedback_wrong': feedback_wrong,
                'correction_rate': _rate(feedback_wrong, feedback_total),
                'samples_confirmed': samples_confirmed,
            })

        total_detections = sum(row['detections'] for row in rows)
        #: 汇总（整段区间）：直接由每周数字相加，保证和表格对得上
        totals = {
            'detections': total_detections,
            'unmatched_rate': _rate(sum(r['unmatched'] for r in rows), total_detections),
            'low_confidence_rate': _rate(sum(r['low_confidence'] for r in rows), total_detections),
            'feedback': sum(r['feedback'] for r in rows),
            'correction_rate': _rate(
                sum(r['feedback_wrong'] for r in rows), sum(r['feedback'] for r in rows),
            ),
            'samples_confirmed': sum(r['samples_confirmed'] for r in rows),
        }

        return Response({
            'generated_at': timezone.now(),
            'default_threshold': round(default_threshold, 4),
            'weeks': rows,
            'totals': totals,
            'notes': [
                '只统计真实用户（游客试用的识别不计入）。',
                '低置信率按**当前**阈值回看历史：阈值调整后，历史周的比例会随之变化。',
                '纠错率 = 用户点“识别错了”的识别类反馈 / 识别类反馈总数。',
            ],
        })
