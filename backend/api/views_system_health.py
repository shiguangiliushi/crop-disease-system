"""
管理端「系统健康」接口（第 157 批）

    GET /api/admin/health/      —— 仅全权管理员

## 为什么要有它

`manage.py check_env` 已经能查出"依赖缺了 / 迁移没跑 / 模型文件没了 / 备份过期 /
注销到期任务没挂"这些**安静的故障** —— 但它只有命令行，
意味着**只有会 SSH 上服务器的人**才看得见；而这些问题里最要命的一条是"备份挂了没人知道，
直到真出事那天"。

这一页把同一套检查搬到界面上（第 117 批起管理端一直在做的事），顺带给出**数据量概览**，
让"这套系统现在什么状态"在一屏里说得清。

## 关键设计：**不重写检查**

接口直接调 `check_env --json`（第 157 批给那个命令加了 `--json` 与结构化 `results`），
而不是在视图里再写一遍检查逻辑 ——
"同一个检查写两份"正是本项目反复强调要避免的（第 16/17 批的计数、第 128 批的双删除口径、
第 149 批的软删除，都是栽在这上面）。

视图这里只补两样命令里没有的东西：**数据量概览**与**媒体目录体积**。
"""
import json
import sys
from io import StringIO
from pathlib import Path

import django
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework import permissions, status
from drf_spectacular.types import OpenApiTypes  # 第 389 批
from drf_spectacular.utils import OpenApiResponse, extend_schema  # 第 389 批：OpenAPI 标注
from rest_framework.response import Response
from rest_framework.views import APIView

from . import backup_utils as bu
from .capabilities import is_full_admin
from .models import DetectionHistory, Feedback
from .models_forum import Comment, Post

User = get_user_model()


def _counts():
    """数据量概览（都是 count()，几十毫秒级；管理端低频访问，不需要缓存）"""
    return {
        'users': User.objects.count(),
        'active_users': User.objects.filter(is_active=True, is_deleted=False).count(),
        'posts': Post.active.count(),
        'comments': Comment.objects.filter(is_deleted=False).count(),
        # 第 439 批：游客试用不算进"系统规模"
        'detections': DetectionHistory.objects.real_users().count(),
        'feedback': Feedback.objects.count(),
        'feedback_pending': Feedback.objects.filter(status='pending').count(),
    }


def _media_size():
    """media 目录体积（备份该多大、磁盘够不够，看这个数最直观）"""
    media_root = Path(getattr(settings, 'MEDIA_ROOT', '') or '')
    if not media_root.exists():
        return {'files': 0, 'bytes': 0, 'mb': 0}
    files = total = 0
    for item in media_root.rglob('*'):
        if item.is_file():
            files += 1
            total += item.stat().st_size
    return {'files': files, 'bytes': total, 'mb': round(total / 1024 / 1024, 1)}


#: 第 252 批：模型指标来自 `docs/模型训练说明.md` 的训练记录（Colab, 验证集 24,595 张）。
#: ⚠️ 这些**不是运行时实时计算**：仓库里没有检测标注，也没有 runs/ 产物，
#:    无法重算 mAP。改模型后必须同步更新这里，否则看板会撒谎。
MODEL_METRICS = {
    'map50': 0.828,
    'precision': 0.89,
    'recall': 0.78,
    'image_size': 640,
    'model': 'YOLOv8n',
    'trained_on': '2026-01 · Google Colab T4 · 50 epochs（patience=20 早停）',
    'val_images': 24595,
    'figures': [
        {'key': 'pr_curve', 'label': 'PR 曲线', 'file': 'pr_curve.webp'},
        {'key': 'confusion_matrix', 'label': '混淆矩阵', 'file': 'confusion_matrix.webp'},
        {'key': 'training_results', 'label': '训练曲线', 'file': 'training_results.webp'},
    ],
}


def _model_metrics() -> dict:
    """静态指标 + 权重信息 + 图片文件名（前端从 /model/ 静态目录取图）。"""
    from django.conf import settings as django_settings
    from pathlib import Path as _Path

    weights = _Path(django_settings.BASE_DIR) / 'api' / 'newmodels' / 'best.pt'
    data = dict(MODEL_METRICS)
    try:
        data['weights_size_bytes'] = weights.stat().st_size
        data['weights_mtime'] = weights.stat().st_mtime
    except OSError:
        data['weights_size_bytes'] = 0

    #: 第 449 批：把"模型现在是什么状态"补全 —— 之前只有静态训练指标和权重大小，
    #: 看不出"进程里到底加载没有、上次预热是什么时候、一共多少类"。
    #: `model_status()` 是只读的，**不会触发加载**（见 ai_service 里的说明）。
    try:
        from .ai_service import model_status

        status = model_status()
        data['classes'] = status.get('classes')
        data['loaded'] = status.get('loaded')
        data['warm_up_at'] = status.get('warm_up_at')
        data['load_seconds'] = status.get('load_seconds')
    except Exception as exc:  # pragma: no cover - 诊断接口不能因为模型坏了就 500
        data['loaded'] = None
        data['status_error'] = str(exc)
    return data


def _runtime_model_stats(days: int = 30) -> dict:
    """第 252 批：**真实使用数据**（与训练指标分开，避免把两件事混为一谈）。

    指标：近 N 天识别量、平均置信度、置信度分桶、用户反馈"准确/不准确"、
    识别最多的病害 Top 5。
    """
    from datetime import timedelta

    from django.db.models import Avg, Count
    from django.utils import timezone

    from .models import DetectionHistory, Feedback

    since = timezone.now() - timedelta(days=days)
    # 第 439 批：14 天趋势同样排除游客（否则试用会把趋势抬起来）
    rows = DetectionHistory.objects.real_users().filter(timestamp__gte=since)

    total = rows.count()
    avg = rows.aggregate(value=Avg('confidence'))['value'] or 0

    buckets = {'lt50': 0, 'p50_70': 0, 'p70_90': 0, 'gte90': 0}
    for value in rows.values_list('confidence', flat=True):
        pct = float(value or 0) * (100 if float(value or 0) <= 1 else 1)
        if pct < 50:
            buckets['lt50'] += 1
        elif pct < 70:
            buckets['p50_70'] += 1
        elif pct < 90:
            buckets['p70_90'] += 1
        else:
            buckets['gte90'] += 1

    feedback = Feedback.objects.filter(category='recognition', timestamp__gte=since)
    accurate = feedback.filter(is_correct=True).count()
    inaccurate = feedback.filter(is_correct=False).count()

    top = (
        rows.exclude(detection_result='')
        .values('detection_result')
        .annotate(n=Count('id'))
        .order_by('-n')[:5]
    )

    return {
        'days': days,
        'total': total,
        'avg_confidence': round(float(avg), 4),
        'buckets': buckets,
        'feedback': {
            'accurate': accurate,
            'inaccurate': inaccurate,
            'accuracy': round(accurate / (accurate + inaccurate), 4) if (accurate + inaccurate) else None,
        },
        'top_diseases': [{'name': row['detection_result'], 'count': row['n']} for row in top],
    }


class AdminHealthView(APIView):
    """系统健康（仅全权管理员）"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 204: None},
    )
    def get(self, request):
        """整页健康数据：`check_env --json` 的检查结果 + 数据量 + 磁盘 + 模型 + 趋势。

        检查逻辑**只**来自 `manage.py check_env`（这里不重写一份）：两套实现迟早
        对不上，而"页面说没问题、命令行说有问题"是最难查的一类故障。
        结果按 `section` 顺序分组，前端据此分段渲染。
        """
        # 与「操作日志」同档：它会暴露服务器路径、依赖版本、是否开了 HTTPS 等部署细节，
        # 不该给内容编辑员看。
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看系统健康'},
                            status=status.HTTP_403_FORBIDDEN)

        # 复用 check_env 的检查（唯一的实现），只取它的 JSON
        buffer = StringIO()
        call_command('check_env', as_json=True, stdout=buffer)
        payload = json.loads(buffer.getvalue() or '{}')

        results = payload.get('results') or []
        problems = payload.get('problems') or []
        warnings = payload.get('warnings') or []

        # 按节分组（保持命令里的顺序：依赖 → 应用 → 运行时 → 生产开关）
        sections = []
        for item in results:
            name = item.get('section') or '其它'
            if not sections or sections[-1]['title'] != name:
                sections.append({'title': name, 'items': []})
            sections[-1]['items'].append({
                'level': item.get('level') or 'ok',
                'text': item.get('text') or '',
            })

        return Response({
            'ok': bool(payload.get('ok')),
            'level': 'fail' if problems else ('warn' if warnings else 'ok'),
            'problems': problems,
            'warnings': warnings,
            'sections': sections,
            'counts': _counts(),
            'media': _media_size(),
            'history': _history(),
            'model': _model_metrics(),  # 第 252 批：模型指标（静态）+ 权重信息
            'model_runtime': _runtime_model_stats(),  # 第 252 批：近 30 天真实使用数据
            'runtime': {
                'debug': bool(settings.DEBUG),
                'python': f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}',
                'django': django.get_version(),
                'database': settings.DATABASES['default']['ENGINE'].rsplit('.', 1)[-1],
                'cache': settings.CACHES['default']['BACKEND'].rsplit('.', 1)[-1],
                'media_root': str(getattr(settings, 'MEDIA_ROOT', '') or ''),
                'backup_root': str(bu.backup_root()),
            },
        })


#: 趋势取最近多少天
HISTORY_DAYS = 14


def _history(days: int = HISTORY_DAYS):
    """
    最近 N 天的健康快照（第 158 批）

    为什么要趋势：环境类故障是**安静**的（定时任务挂了、备份没跑成），
    "最新备份是 3 天前"和"这 14 天一直在跑"是两种完全不同的安心程度。
    快照由 `manage.py health_snapshot` 每天记一条（建议挂定时任务）。

    `days` 参数是给系统助手用的（`api/assistant/ops/tools.py`）：那边要按问题
    要 7 天还是 30 天。**口径只此一份** —— 让助手自己再查一遍 `HealthSnapshot`
    就会出现"页面说缺 2 天、助手说缺 3 天"这种最坏的情况。
    """
    from datetime import timedelta

    from django.utils import timezone

    from .models_health import HealthSnapshot

    since = timezone.localdate() - timedelta(days=days - 1)
    rows = list(HealthSnapshot.objects.filter(snapshot_date__gte=since))
    by_date = {row.snapshot_date: row for row in rows}

    # 补齐"没有快照的那几天" —— 缺的那天本身就是信息（说明定时任务没跑）
    days_list = []
    for offset in range(days):
        day = since + timedelta(days=offset)
        row = by_date.get(day)
        days_list.append({
            'date': day.isoformat(),
            'recorded': row is not None,
            'level': (row.level if row else None),
            'problem_count': (row.problem_count if row else 0),
            'warning_count': (row.warning_count if row else 0),
            'counts': (row.counts if row else {}),
            'notes': (row.notes if row else ''),
        })
    return {
        'days': days_list,
        'recorded_days': sum(1 for day in days_list if day['recorded']),
        'window': days,
        'latest_date': days_list[-1]['date'] if days_list else None,
        'hint': 'python manage.py health_snapshot  # 每天记一条（挂定时任务才有连续趋势）',
    }
