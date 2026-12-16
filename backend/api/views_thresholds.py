"""管理端「置信度阈值」（第 450 批）。

## 为什么放在管理端

阈值决定了"什么算确诊、什么要提示复核"。它不是部署参数（改一次要重启），
而应该像病害百科一样**由管理员在线调整**，并且留痕 —— 所以走这个接口，
不用 Django admin。

## 口径

- `GET` 返回 **39 个模型类别**（来自 `AIService.class_names`）与当前生效值；
  `is_custom=false` 表示该类别使用全局默认（`AI_MIN_CONFIDENCE`）；
- `PUT` 接收整表提交（`items: [{identifier, min_confidence}]`），只处理与库里不同的项；
  把某一类**改回默认值**等价于删除该行的覆盖；
- 每次保存写一条审计日志 `model.threshold_update`，detail 里是 `类名 旧→新` 的清单。

## 为什么不直接丢结果

阈值只影响响应里的 `low_confidence` 标记（见 `api/thresholds.py`），
`DetectionHistory` 仍然记录原始置信度 —— "看起来像晚疫病但只有 0.42"
对用户比"什么都没识别出来"更有价值，关键是**标注出来让人复核**。
"""
from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import thresholds
from .audit import log_admin_action
from .capabilities import is_full_admin
from .models_threshold import ModelThreshold


#: 模型类别 → 中文名（第 456 批补全）。
#:
#: 词库（`PestInfo`）只有 38 条，模型有 39 类 —— 差额那几类（甜椒、南瓜、柑橘、
#: 葡萄 Esca/叶枯、玉米灰斑、番茄二斑叶螨…）在词库里没有词条，于是界面只能显示
#: `Pepper, bell · Bacterial spot` 这种英文，管理员认不出。
#:
#: 模型类别是**固定的 39 个**，所以这里直接给全量中文名做兜底：
#: 词库有词条的优先用词条名（改词条即生效），没有的用这张表，再没有才退回英文。
CLASS_LABELS = {
    # 非病害
    'Background_without_leaves': '背景（无叶片）',
    'healthy_plant': '未检出病斑（健康）',
    'no_leaf': '没有识别到叶片',
    # 词库里没有的病害 / 健康类
    #: ⚠️ 第 461 批：这 8 个名字按**词条草稿修订版**校正过（`docs/knowledge_base/
    #: 归档/待审核_新增8条词条.md`）。修正点：
    #:   · `Grape___Leaf_blight` 是国内"葡萄大褐斑病"，不是"叶枯病"（直译）；
    #:   · `Grape___Esca` 国内通称"葡萄衰枯病"；
    #:   · `Pepper,_bell___Bacterial_spot` 是"细菌性疮痂病"（疮痂本身就是细菌性症状）；
    #:   · `Tomato___Spider_mites` 俗称**白蜘蛛** —— "红蜘蛛"通常指朱砂叶螨，别混。
    'Corn___Cercospora_leaf_spot Gray_leaf_spot': '玉米灰斑病（尾孢叶斑病）',
    'Grape___Esca_(Black_Measles)': '葡萄衰枯病（黑麻疹）',
    'Grape___Leaf_blight_(Isariopsis_Leaf_Spot)': '葡萄大褐斑病',
    'Orange___Haunglongbing_(Citrus_greening)': '柑橘黄龙病',
    'Pepper,_bell___Bacterial_spot': '甜椒细菌性疮痂病',
    'Pepper,_bell___healthy': '健康甜椒',
    'Squash___Powdery_mildew': '南瓜（瓜类）白粉病',
    'Tomato___Spider_mites Two-spotted_spider_mite': '番茄二斑叶螨（白蜘蛛）',
}

#: 兼容旧名字（本批之前叫 EXTRA_LABELS）
EXTRA_LABELS = CLASS_LABELS


def _label(identifier: str) -> str:
    """`Tomato___Late_blight` → `Tomato · Late blight`（英文兜底，只做展示）。"""
    return (identifier or '').replace('___', ' · ').replace('_', ' ')


def _norm(text: str) -> str:
    """归一化用于匹配：`Tomato___Late_blight` 与 `tomato_late_blight` 都能对上。"""
    import re

    return re.sub(r'[^a-z0-9]', '', (text or '').lower())


#: 标签缓存（秒）。词库改名后最多 1 分钟生效，避免每次打开页面做 39 次查询。
LABEL_TTL = 60.0
_label_cache: dict[str, str] = {}
_label_at: float = 0.0


def _chinese_labels() -> dict[str, str]:
    """`{模型类名: 中文词条名}` —— **复用 `pest_lookup.find_pest_info`**。

    ⚠️ 第 463 批：这里原来自己写了一套归一化匹配（去非字母数字 + 小写 + 试两段），
    结果有两条永远匹配不上：

    - `Orange___Haunglongbing_(Citrus_greening)`：模型类名把 Huanglongbing 拼成了
      **Haunglongbing**，而库里是 `citrus_greening` —— 拼写不一致，字符串匹配必失败；
    - `Pepper,_bell___healthy`：库里是 `pepper_healthy`（没有 `bell`）。

    而 `find_pest_info` 的**词元覆盖**规则（`citrus_greening ⊆ …`、`pepper_healthy ⊆ …`）
    本来就能匹配 —— 项目里已有这一份实现，再写第二份就是重复造轮子，
    而且两份规则必然逐渐分叉。现在只保留一条路径。
    """
    global _label_cache, _label_at
    import time

    now = time.time()
    if _label_cache and now - _label_at < LABEL_TTL:
        return _label_cache

    from .ai_service import AIService
    from .pest_lookup import find_pest_info

    labels: dict[str, str] = {}
    for class_name in AIService.class_names:
        try:
            pest, _note = find_pest_info(class_name)
        except Exception:  # pragma: no cover - 一个类别查坏了不该拖垮整页
            pest = None
        if pest is not None:
            labels[class_name] = pest.name

    _label_cache = labels
    _label_at = now
    return labels


def invalidate_labels() -> None:
    """词条改动后调用（管理端编辑词条时）—— 让标签缓存立刻失效。"""
    global _label_cache, _label_at
    _label_cache = {}
    _label_at = 0.0


def _payload() -> dict:
    """当前生效的阈值表（39 类全量，含未覆盖的默认值）。"""
    from .ai_service import AIService

    stored = {row.identifier: row for row in ModelThreshold.objects.all()}
    default = thresholds.default_min_confidence()
    labels = _chinese_labels()          # 第 453 批：优先显示中文词条名
    items = []
    for identifier in AIService.class_names:
        row = stored.get(identifier)
        items.append({
            'identifier': identifier,
            #: 优先级：**词库**（改词条即生效）→ 内置表 → 英文类名
            'label': (labels.get(identifier)
                      or CLASS_LABELS.get(identifier)
                      or _label(identifier)),
            #: 副行只在"和主行不一样"时才有意义（否则页面上会看到两遍同样的英文）
            'label_en': _label(identifier) if (
                labels.get(identifier) or CLASS_LABELS.get(identifier)
            ) else '',
            'min_confidence': round(row.min_confidence if row else default, 4),
            'is_custom': row is not None,
            'note': row.note if row else '',
            'updated_at': row.updated_at if row else None,
        })
    # 库里存在但已不在模型类别表里的配置也要露出来 —— 否则"删了类却还留着阈值"
    for identifier, row in stored.items():
        if identifier not in AIService.class_names:
            items.append({
                'identifier': identifier,
                'label': (labels.get(identifier)
                          or CLASS_LABELS.get(identifier)
                          or _label(identifier)),
                'label_en': _label(identifier) if (
                    labels.get(identifier) or CLASS_LABELS.get(identifier)
                ) else '',
                'min_confidence': round(row.min_confidence, 4),
                'is_custom': True,
                'note': row.note,
                'updated_at': row.updated_at,
                'orphan': True,
            })
    return {'default': round(default, 4), 'items': items}


class AdminThresholdView(APIView):
    """`GET/PUT /api/admin/thresholds/`（仅全权管理员）。"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看置信度阈值'},
                            status=status.HTTP_403_FORBIDDEN)
        return Response(_payload())

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def put(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以调整置信度阈值'},
                            status=status.HTTP_403_FORBIDDEN)

        items = request.data.get('items')
        if not isinstance(items, list) or not items:
            return Response({'detail': 'items 必须是非空数组'},
                            status=status.HTTP_400_BAD_REQUEST)

        default = thresholds.default_min_confidence()
        changes: list[str] = []
        for item in items:
            if not isinstance(item, dict):
                return Response({'detail': 'items 里每一项都必须是对象'},
                                status=status.HTTP_400_BAD_REQUEST)
            identifier = str(item.get('identifier') or '').strip()
            if not identifier:
                return Response({'detail': 'identifier 不能为空'},
                                status=status.HTTP_400_BAD_REQUEST)
            try:
                value = float(item.get('min_confidence'))
            except (TypeError, ValueError):
                return Response({'detail': f'{identifier} 的 min_confidence 不是数字'},
                                status=status.HTTP_400_BAD_REQUEST)
            if not 0.0 <= value <= 1.0:
                return Response({'detail': f'{identifier} 的 min_confidence 必须在 0~1 之间'},
                                status=status.HTTP_400_BAD_REQUEST)
            value = round(value, 4)

            row = ModelThreshold.objects.filter(identifier=identifier).first()
            old = row.min_confidence if row else default
            if abs(old - value) < 1e-9:
                continue  # 没变，不写库也不记日志

            if value == round(default, 4):
                if row:
                    row.delete()
                changes.append(f'{_label(identifier)} {old:.2f}→默认({default:.2f})')
            else:
                if row:
                    row.min_confidence = value
                    row.updated_by = request.user
                    row.save(update_fields=['min_confidence', 'updated_by', 'updated_at'])
                else:
                    ModelThreshold.objects.create(
                        identifier=identifier, min_confidence=value, updated_by=request.user,
                    )
                changes.append(f'{_label(identifier)} {old:.2f}→{value:.2f}')

        if changes:
            thresholds.invalidate()  # 改完立刻生效，不等 60 秒缓存过期
            log_admin_action(
                actor=request.user, action='model.threshold_update',
                target_type='model_threshold', target_id='',
                target_repr='识别置信度阈值',
                detail='；'.join(changes[:20]) + ('…' if len(changes) > 20 else ''),
                request=request,
            )

        payload = _payload()
        payload['changed'] = len(changes)
        return Response(payload)
