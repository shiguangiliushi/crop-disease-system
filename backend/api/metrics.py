"""请求指标采集（Prometheus 文本格式，手写实现，不引 SDK）。

按**路由模板**统计请求数、状态码与耗时分布，另暴露 DB 大小、磁盘占用、
media 文件数、24h 识别数、5min 登录失败数。

计数器在进程内存里（重启清零，Prometheus 用 rate() 自行处理），因此
`manage.py` 这类**另一个进程读不到**它们 —— 告警命令改从 nginx 日志与
数据库取信号，见 `check_alerts`。
"""

import os
import threading
import time
from collections import defaultdict

#: 直方图分桶（秒），覆盖"接口快"到"推理慢"。
DURATION_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

#: 进程启动时刻（算 up 时间用）
PROCESS_START = time.time()

_lock = threading.Lock()
#: {(method, route, status_code): 次数}
_requests = defaultdict(int)
#: {(route, bucket_index, bucket上限)} → 实际上用 (route) → [counts...] 更省
_duration_counts = defaultdict(lambda: [0] * (len(DURATION_BUCKETS) + 1))
_duration_sum = defaultdict(float)
_duration_total = defaultdict(int)


def _route_of(request):
    """取**路由模板**（如 `/api/pests/<str:x>/`），不用完整 URL。

    完整 URL 带 ID / 搜索词，基数无穷大（Prometheus 反模式）；模板只有几十个。
    """
    match = getattr(request, 'resolver_match', None)
    if match is None:
        return 'unmatched'
    path = getattr(match, 'route', '') or ''
    if not path:
        return 'unmatched'
    # Django 的 `route` 不带前导斜杠（`api/model-version/`），补上更好读
    return path if path.startswith('/') else '/' + path


def record(method: str, route: str, status_code: int, duration: float) -> None:
    """记一条请求。中间件调用它，测试也可以直接调。"""
    with _lock:
        _requests[(method, route, status_code)] += 1
        counts = _duration_counts[route]
        for index, upper in enumerate(DURATION_BUCKETS):
            if duration <= upper:
                counts[index] += 1
                break
        else:
            counts[-1] += 1  # +Inf 桶
        _duration_sum[route] += duration
        _duration_total[route] += 1


def reset() -> None:
    """清空计数（测试用；生产不要调）。"""
    with _lock:
        _requests.clear()
        _duration_counts.clear()
        _duration_sum.clear()
        _duration_total.clear()


def request_stats():
    """给告警/后台页面用的短摘要（只读）。"""
    with _lock:
        total = sum(_requests.values())
        errors = sum(count for (method, route, code), count in _requests.items() if code >= 500)
        slow = sum(
            1 for route, counts in _duration_counts.items()
            for index, count in enumerate(counts)
            # 最后一档（+Inf）与 5s 档之后都算慢
            if index >= len(DURATION_BUCKETS) - 2 for _ in range(count)
        )
    return {'total': total, 'errors': errors, 'error_rate': (errors / total) if total else 0.0,
            'slow': slow}


def _escape(value: str) -> str:
    return str(value).replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ')


def _line(name, labels, value):
    if labels:
        rendered = ','.join(f'{k}="{_escape(v)}"' for k, v in labels.items())
        return f'{name}{{{rendered}}} {value}'
    return f'{name} {value}'


def _env_metrics():
    """环境类指标（每次抓取现算；都不贵）。"""
    from django.conf import settings

    lines = []

    # 数据库大小
    db_bytes = 0
    try:
        db = settings.DATABASES.get('default', {})
        if 'sqlite3' in str(db.get('ENGINE', '')):
            path = str(db.get('NAME') or '')
            if path and os.path.exists(path):
                db_bytes = os.path.getsize(path)
    except Exception:  # noqa: BLE001 - 指标采集不该影响抓取
        pass
    lines.append(('# TYPE app_db_size_bytes gauge', 'app_db_size_bytes', db_bytes))

    # 磁盘（媒体目录所在分区）
    media_root = str(getattr(settings, 'MEDIA_ROOT', '') or '.')
    try:
        usage = os.statvfs(media_root) if hasattr(os, 'statvfs') else None
    except OSError:
        usage = None
    if usage is not None:
        free = usage.f_bavail * usage.f_frsize
        total = usage.f_blocks * usage.f_frsize
        used_ratio = (total - free) / total if total else 0.0
        lines.append(('# TYPE app_disk_free_bytes gauge', 'app_disk_free_bytes', free))
        lines.append(('# TYPE app_disk_used_ratio gauge', 'app_disk_used_ratio', round(used_ratio, 4)))
    else:
        # Windows（开发机）没有 statvfs：用 shutil 兜底
        try:
            import shutil

            usage = shutil.disk_usage(media_root)
            lines.append(('# TYPE app_disk_free_bytes gauge', 'app_disk_free_bytes', usage.free))
            lines.append(('# TYPE app_disk_used_ratio gauge', 'app_disk_used_ratio',
                          round(usage.used / usage.total, 4) if usage.total else 0.0))
        except OSError:
            pass

    # media 文件数
    media_files = 0
    try:
        for _root, _dirs, files in os.walk(media_root):
            media_files += len(files)
    except OSError:
        pass
    lines.append(('# TYPE app_media_files_total gauge', 'app_media_files_total', media_files))

    # 业务量：识别次数 / 登录失败（各一次查询，抓取间隔通常 15~60 秒，可以接受）
    from datetime import timedelta

    from django.utils import timezone

    from .models import DetectionHistory
    from .models_auth_event import AuthEvent

    now = timezone.now()
    lines.append(('# TYPE app_detections_24h gauge', 'app_detections_24h',
                  DetectionHistory.objects.filter(timestamp__gte=now - timedelta(hours=24)).count()))
    lines.append(('# TYPE app_auth_failures_5m gauge', 'app_auth_failures_5m',
                  AuthEvent.objects.filter(event='login_fail',
                                           created_at__gte=now - timedelta(minutes=5)).count()))
    return lines


def render_prometheus() -> str:
    """输出 Prometheus 文本格式（`Content-Type: text/plain; version=0.0.4`）。"""
    lines = [
        '# HELP app_info 应用信息（值恒为 1）',
        '# TYPE app_info gauge',
        _line('app_info', {'service': 'crop-disease-backend'}, 1),
        '# HELP app_process_start_time_seconds 进程启动时间（Unix 秒）',
        '# TYPE app_process_start_time_seconds gauge',
        f'app_process_start_time_seconds {PROCESS_START:.3f}',
    ]

    with _lock:
        requests_snapshot = dict(_requests)
        duration_counts = {k: list(v) for k, v in _duration_counts.items()}
        duration_sum = dict(_duration_sum)
        duration_total = dict(_duration_total)

    lines += [
        '# HELP app_http_requests_total 按方法/路由/状态码统计的请求数',
        '# TYPE app_http_requests_total counter',
    ]
    for (method, route, code), count in sorted(requests_snapshot.items()):
        lines.append(_line('app_http_requests_total',
                           {'method': method, 'route': route, 'status': code}, count))

    lines += [
        '# HELP app_http_errors_total 5xx 响应数（按路由）',
        '# TYPE app_http_errors_total counter',
    ]
    error_by_route = defaultdict(int)
    for (_method, route, code), count in requests_snapshot.items():
        if code >= 500:
            error_by_route[route] += count
    for route, count in sorted(error_by_route.items()):
        lines.append(_line('app_http_errors_total', {'route': route}, count))

    lines += [
        '# HELP app_http_request_duration_seconds 请求耗时（秒）',
        '# TYPE app_http_request_duration_seconds histogram',
    ]
    for route, counts in sorted(duration_counts.items()):
        cumulative = 0
        for index, upper in enumerate(DURATION_BUCKETS):
            cumulative += counts[index]
            lines.append(_line('app_http_request_duration_seconds_bucket',
                               {'route': route, 'le': upper}, cumulative))
        cumulative += counts[-1]
        lines.append(_line('app_http_request_duration_seconds_bucket',
                           {'route': route, 'le': '+Inf'}, cumulative))
        lines.append(_line('app_http_request_duration_seconds_sum', {'route': route},
                           round(duration_sum.get(route, 0.0), 6)))
        lines.append(_line('app_http_request_duration_seconds_count', {'route': route},
                           duration_total.get(route, 0)))

    for help_and_type, name, value in _env_metrics():
        lines.append(help_and_type)
        lines.append(_line(name, {}, value))

    return '\n'.join(lines) + '\n'


class MetricsMiddleware:
    """记录每个请求的路由、状态码与耗时。

    放在 MIDDLEWARE **最后一项**：这样它测到的是"包含前面所有中间件"的真实耗时。
    跳过 `/api/metrics` 自己（否则抓取行为会污染统计数据）。
    """

    SKIP_PATHS = ('/api/metrics',)

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''
        if any(path.startswith(prefix) for prefix in self.SKIP_PATHS):
            return self.get_response(request)

        started = time.perf_counter()
        response = self.get_response(request)
        duration = time.perf_counter() - started

        try:
            record(request.method, _route_of(request), int(response.status_code), duration)
        except Exception:  # noqa: BLE001 - 指标失败绝不能影响响应
            pass
        return response
