"""
健康检查（第 94 批）

==================================================================
为什么需要它
==================================================================
在这之前，判断"服务到底活着没"只能靠请求一个业务接口 —— 而那需要登录、会碰业务数据、
还可能因为某条数据有问题而失败（于是"服务正常"被误报成"挂了"）。
反向的问题更麻烦：服务起来了但**数据库连不上 / 迁移没跑 / 模型文件丢了**，
业务接口才开始一个个 500，而在那之前没有任何信号。

    GET /api/health/              → 轻量：进程活着 + 数据库 + 缓存（约 1~2 次查询）
    GET /api/health/?deep=true    → 深度：额外检查迁移是否应用、模型文件是否就位

约定：
  · **不需要认证**：探针没法登录；
  · 健康返回 **200**，不健康返回 **503**（这样负载均衡/监控不用解析 body）；
  · body 里逐项列出每个检查的结果与耗时 —— 排查时一眼能看出是哪一环慢/坏；
  · 不泄露敏感信息：不回显数据库密码、密钥、完整路径（只给相对路径与文件名）。

为什么深度检查要单独开关：`?deep=true` 会碰迁移表与文件系统，
不适合每秒被探针打一次；默认的轻量版足够回答"要不要把这个实例摘掉"。
"""
import logging
import time

from django.conf import settings
from django.db import connection
from rest_framework import permissions
from drf_spectacular.types import OpenApiTypes  # 第 389 批
from drf_spectacular.utils import OpenApiResponse, extend_schema  # 第 389 批：OpenAPI 标注
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

#: 进程启动时刻（用于 uptime；模块导入即记录）
_PROCESS_STARTED_AT = time.time()


def _check_database():
    """数据库连通性 + 往返耗时"""
    started = time.perf_counter()
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        return True, round((time.perf_counter() - started) * 1000, 1), ''
    except Exception as exc:  # noqa: BLE001
        return False, round((time.perf_counter() - started) * 1000, 1), str(exc)[:200]


def _check_cache():
    """
    缓存读写。

    为什么值得单列：限流计数器就存在缓存里。缓存坏掉时界面看着一切正常，
    但**限流会静默失效**（每个请求都算"第一次"），属于看不见的降级。
    另外 LocMemCache 不跨进程 —— gunicorn 多 worker 时每个进程各算一份计数，
    限额实际被放大 N 倍（见第 97 批的 settings.CACHES 说明）。
    """
    started = time.perf_counter()
    try:
        from django.core.cache import cache
        cache.set('health:probe', 'ok', 10)
        ok = cache.get('health:probe') == 'ok'
        return ok, round((time.perf_counter() - started) * 1000, 1), '' if ok else '缓存读写不一致'
    except Exception as exc:  # noqa: BLE001
        return False, round((time.perf_counter() - started) * 1000, 1), str(exc)[:200]


def _check_migrations():
    """是否有未应用的迁移（部署时最常忘的一步）"""
    try:
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        return (not pending), f'{len(pending)} 个未应用' if pending else 'up-to-date'
    except Exception as exc:  # noqa: BLE001
        return False, f'检查失败：{str(exc)[:120]}'


def _check_model():
    """识别模型权重是否存在（缺了会让识别接口 503，但服务本身还活着）"""
    from pathlib import Path
    base = Path(settings.BASE_DIR)
    #: 第 628 批：`yolov8n.pt` 已移出仓库（训练基础模型，从不参与识别）；
    #: 线上检测权重由 `DJANGO_DETECT_MODEL_PATH` 指定（best_plantdoc17.pt，不入库），
    #: 这里仍以"有可加载的分类/回退权重"作为模型就绪判据。
    for rel in ('api/newmodels/best.pt', 'api/models/best.pt'):
        path = base / rel
        if path.exists():
            return True, f'{rel}（{path.stat().st_size / 1024 / 1024:.1f} MB）'
    return False, '未找到权重文件'


class HealthView(APIView):
    """健康检查（匿名可访问）"""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # 探针不带头；顺带避免 Token 查询

    #: ⚠️ **必须显式清空限流类**（第 97 批实测发现的）
    #: DRF 的限流计数存在 cache 里。如果保留了默认限流（DRF 默认按 settings 的
    #: DEFAULT_THROTTLE_CLASSES 走），那么**缓存一挂，健康检查自己先 500** ——
    #: 恰好是最需要它报出"缓存不可用"的时候。实测：配了一个连不上的 Redis，
    #: `/api/health/` 抛 TimeoutError 而不是返回 `cache.ok=false`。
    #: 健康检查本来也不该被限流（探针是机器，固定频率）。
    throttle_classes = []

    @staticmethod
    def _is_staff(request) -> bool:
        """是否是管理员（用于放行 deep 检查）。匿名请求一律 False。"""
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        return bool(getattr(user, "is_staff", False)
                    or getattr(user, "is_superuser", False)
                    or getattr(user, "role", "") == "ADMIN")

    @extend_schema(
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 204: None},
    )
    def get(self, request):
        """返回逐项检查结果：整体健康 200、不健康 503；缓存/模型问题只标记 degraded。

        为什么缓存坏掉不判 503：业务照样能跑，只是限流静默失效，把它算成
        "服务不可用"会让负载均衡摘掉一个还能干活的实例。反过来，深度检查
        （迁移、模型权重）必须管理员才给 —— 见下面第 354 批的说明。
        """
        # 第 354 批：**深度检查只给管理员**。
        # `deep=1` 会额外暴露：迁移是否落后（哪条没跑）、模型权重路径与体积、
        # 以及 uptime。这些对排障有用，但没必要让匿名访客拿到 ——
        # 攻击者据此可以判断"这个实例多久没重启、模型文件放在哪、有没有漏迁移"。
        # 浅层检查（DB / 缓存 / 存活）仍然匿名可用，探针不受影响。
        requested_deep = str(request.query_params.get('deep', '')).lower() in ('1', 'true', 'yes')
        deep = requested_deep and self._is_staff(request)
        started = time.perf_counter()

        checks = {}
        healthy = True

        db_ok, db_ms, db_err = _check_database()
        checks['database'] = {'ok': db_ok, 'ms': db_ms}
        if db_err:
            checks['database']['error'] = db_err
        healthy = healthy and db_ok

        cache_ok, cache_ms, cache_err = _check_cache()
        cache_shared = getattr(settings, 'CACHE_IS_SHARED', None)
        checks['cache'] = {
            'ok': cache_ok,
            'ms': cache_ms,
            'backend': settings.CACHES['default']['BACKEND'].rsplit('.', 1)[-1],
            # 第 97 批：跨进程共享与否直接决定限流是否真的生效（见 settings 里的说明）
            'shared_across_processes': cache_shared,
        }
        if cache_err:
            checks['cache']['error'] = cache_err
        # 缓存坏掉不算"服务不可用"（业务仍能跑，只是限流不准），所以不参与 healthy 判定
        # —— 但它会以 degraded 的形式出现在 body 里，监控应当据此告警。
        # 第 97 批新增：生产下**不共享**的缓存同样降级（多 worker 时限流失效）。
        cache_degraded = (not cache_ok) or (not settings.DEBUG and cache_shared is False)

        # 第 537 批：模型加载状态（浅层、不含路径）。
        # 起因：生产上 API 返回 leaves=0，而新开进程里 leaves=8 —— 需要一条命令就能
        # 看出"处理请求的这个 worker 到底加载了没有"，而不是翻日志猜。
        try:
            from .ai_service import AIService

            detector = getattr(AIService, 'detect_model', None)
            checks['models'] = {
                'classifier_loaded': getattr(AIService, 'model', None) is not None,
                'detector_configured': bool((getattr(settings, 'DETECT_MODEL_PATH', '') or '').strip()),
                'detector_loaded': detector is not None,
                'detector_classes': len(getattr(detector, 'names', {}) or {}),
            }
        except Exception as exc:  # noqa: BLE001 —— 健康检查不能因为这里挂掉
            checks['models'] = {'error': f'{type(exc).__name__}: {exc}'}

        # 第 577 批：质量预检的开关状态（关掉了要能看出来，否则"为什么没提示"没法查）
        checks['image_quality'] = {
            'enabled': bool(getattr(settings, 'IMAGE_QUALITY_ENABLED', True)),
            'max_pixels': int(getattr(settings, 'IMAGE_QUALITY_MAX_PIXELS', 30_000_000)),
            'hard_max_pixels': int(getattr(settings, 'IMAGE_QUALITY_HARD_MAX_PIXELS', 80_000_000)),
        }

        if deep:
            mig_ok, mig_detail = _check_migrations()
            checks['migrations'] = {'ok': mig_ok, 'detail': mig_detail}
            healthy = healthy and mig_ok

            model_ok, model_detail = _check_model()
            checks['model'] = {'ok': model_ok, 'detail': model_detail}
            # 模型缺失不判 503：服务是活的，只有识别这一条链路不可用
            # （healthy 不参与，但 body 里明确标出来）

        payload = {
            'status': 'ok' if healthy else 'unhealthy',
            'degraded': bool(
                healthy and (
                    cache_degraded
                    or (deep and not checks['model']['ok'])
                )
            ),
            'time': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            'uptime_seconds': round(time.time() - _PROCESS_STARTED_AT, 1),
            'debug': settings.DEBUG,
            'checks': checks,
            'took_ms': round((time.perf_counter() - started) * 1000, 1),
        }

        if not healthy:
            logger.warning('健康检查未通过：%s', checks)

        return Response(payload, status=200 if healthy else 503)
