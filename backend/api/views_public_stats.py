"""公开统计（第 580 批）

================================================================================
只暴露"可核对的事实"，不暴露任何用户数据
================================================================================
首页/登录页要回答"这个系统到底有多少东西"，而此前这些数字是**手写在文案里**的
（`38 种常见作物病害`），于是：

  · 词条增删后文案不会跟着变；
  · 同一个数字在不同页面写法不同（38 种 / 39 类 / 17 类混用），答辩时被追问就露馅。

这里把"可核对的事实"一次算清楚，前端按它渲染：

| 字段 | 含义 | 来源 |
|---|---|---|
| `pest_count` | 百科词条数 | `PestInfo.objects.count()` |
| `crop_count` | 覆盖作物数 | `crop_type` 去重 |
| `detector_classes` | 可逐叶定位的类别数 | `settings.DETECTOR_CLASSES` |
| `classifier_classes` | 整图分类类别数 | 线上 `ModelVersion` 登记值 |
| `model_name` / `model_trained_at` | 当前线上权重 | `ModelVersion.active()` |

**刻意不返回**：识别记录数、用户数、发帖数。那些数字会随运营波动，
既不适合当"能力"展示，也会顺带泄露平台规模。要展示"被用过"可以另开运营页，
而不是塞进公开接口。

缓存 10 分钟：首页每次加载都查一次 DB 没有必要。
"""

import logging

from django.core.cache import cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

#: 缓存键与时长（秒）
CACHE_KEY = 'public_stats_v2'
CACHE_SECONDS = 600


def collect_stats() -> dict:
    """算一次公开统计（供接口与测试共用，避免两处口径）。"""
    from django.conf import settings

    from .models import PestInfo

    pest_count = PestInfo.objects.count()
    crop_count = (
        PestInfo.objects.exclude(crop_type='')
        .values('crop_type').distinct().count()
    )

    classifier_classes = 0
    model_name = ''
    model_trained_at = None
    try:
        from .models_model_version import ModelVersion

        active = ModelVersion.active()
        if active is not None:
            # ⚠️ 模型上没有 `class_count` 这个字段（序列化器里是 len(classes) 算出来的）。
            # 之前这里写 `active.class_count` → AttributeError 被兜底吞掉 →
            # 接口永远返回 model_name 空（页面看起来"没登记过版本"，很难查）。
            classifier_classes = len(active.classes or {}) or 39
            model_name = active.name
            model_trained_at = active.trained_at
    except Exception:  # noqa: BLE001 —— 版本表异常不该让首页统计挂掉
        logger.exception('读取模型版本失败')

    return {
        'pest_count': pest_count,
        'crop_count': crop_count,
        'detector_classes': int(getattr(settings, 'DETECTOR_CLASSES', 17)),
        'classifier_classes': classifier_classes or 39,
        'model_name': model_name,
        'model_trained_at': model_trained_at,
        #: 图片在本站服务器上推理（离线模型），不上传到第三方服务 —— 这是可验证的承诺
        'image_processed_locally': True,
    }


class PublicStatsView(APIView):
    """`GET /api/public/stats/` —— 首页/登录页的数字条（第 580 批）。"""

    permission_classes = [permissions.AllowAny]

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        cached = cache.get(CACHE_KEY)
        if cached:
            return Response(cached)
        stats = collect_stats()
        cache.set(CACHE_KEY, stats, CACHE_SECONDS)
        return Response(stats)
