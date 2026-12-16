"""识别质量指标的计算（第 452 批，第 455 批抽出复用）。

## 为什么单独一个模块

指标既要从**管理端接口**（`views_quality`）返回，也要给**系统助手**当工具用
（"本周低置信率多少"）。如果两处各算一遍，口径迟早不一致 ——
而"两个地方报不同数字"是最难被发现的一类错误。

所以计算只写在这里，接口与工具都只是取数 + 换个形状输出。
"""
from __future__ import annotations

import datetime as dt

from django.utils import timezone

from . import thresholds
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


def weekly_metrics(weeks: int = 8) -> dict:
    """按自然周（周一起）统计：识别量 / 未收录 / 低置信 / 纠错 / 确认样本。"""
    weeks = max(1, min(int(weeks or 8), MAX_WEEKS))
    today = timezone.localdate()
    this_week = _week_start(today)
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
        )
        total = unmatched = low_conf = 0
        for item in detections.select_related('pest_info').only('confidence', 'pest_info'):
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
            verify_status='confirmed', timestamp__gte=start_dt, timestamp__lte=end_dt,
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
    return {
        'generated_at': timezone.now(),
        'default_threshold': round(default_threshold, 4),
        'weeks': rows,
        'totals': totals,
    }
