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


def _label(identifier: str) -> str:
    """`Tomato___Late_blight` → `Tomato · Late blight`（只做展示，不改数据）。"""
    return (identifier or '').replace('___', ' · ').replace('_', ' ')


def _payload() -> dict:
    """当前生效的阈值表（39 类全量，含未覆盖的默认值）。"""
    from .ai_service import AIService

    stored = {row.identifier: row for row in ModelThreshold.objects.all()}
    default = thresholds.default_min_confidence()
    items = []
    for identifier in AIService.class_names:
        row = stored.get(identifier)
        items.append({
            'identifier': identifier,
            'label': _label(identifier),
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
                'label': _label(identifier),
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
