"""模型版本的管理端接口（第 532 批）

    GET  /api/admin/model-versions/              列出所有登记过的版本
    POST /api/admin/model-versions/<pk>/activate/ 把某一版设为线上

## 为什么需要它

第 528 批做了 `ModelVersion` 表与管理命令，但只能命令行操作 ——
换版本时得到服务器上敲命令，且看不到"历史上都登记过什么"。这两个接口把它们搬到后台，
并**写一条管理审计日志**（换模型是影响全站识别结果的动作，必须有痕）。
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .audit import log_admin_action
from .models_model_version import ModelVersion
from .capabilities import IsUserAdmin


def _serialize(version: ModelVersion) -> dict:
    return {
        'id': version.id,
        'name': version.name,
        'is_active': version.is_active,
        'trained_at': version.trained_at.isoformat() if version.trained_at else None,
        'created_at': version.created_at.isoformat() if version.created_at else None,
        'class_count': len(version.classes or {}),
        'metrics': version.metrics or {},
        'weights_sha256': (version.weights_sha256 or '')[:16],
        'classes_sha256': (version.classes_sha256 or '')[:16],
        'notes': version.notes or '',
    }


class AdminModelVersionListView(APIView):
    """列出全部模型版本（按线上优先、登记时间倒序）。"""

    permission_classes = [IsUserAdmin]

    def get(self, request):
        queryset = ModelVersion.objects.all().order_by('-is_active', '-created_at')
        rows = [_serialize(version) for version in queryset]
        active = next((row for row in rows if row['is_active']), None)
        return Response({
            'status': 'success',
            'count': len(rows),
            'active': active,
            'results': rows,
        })


class AdminModelVersionActivateView(APIView):
    """把指定版本设为线上（自动取消其它版本）。"""

    permission_classes = [IsUserAdmin]

    def post(self, request, pk):
        version = get_object_or_404(ModelVersion, pk=pk)

        if version.is_active:
            return Response({'status': 'success', 'detail': '该版本已经是线上版本',
                             'id': version.id, 'name': version.name})

        previous = ModelVersion.active()
        version.is_active = True
        version.save()  # save() 里会取消其它版本

        log_admin_action(
            request.user, 'model_version.activate', target_type='model_version',
            target_id=str(version.id),
            detail=(f'切换识别模型版本：{previous.name if previous else "（无）"} → {version.name}'),
            request=request,
        )

        return Response({
            'status': 'success',
            'id': version.id,
            'name': version.name,
            'previous': previous.name if previous else None,
        }, status=status.HTTP_200_OK)
