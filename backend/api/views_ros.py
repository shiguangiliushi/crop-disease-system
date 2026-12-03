"""
机器人（ROS 2）识别结果回传入库接口（第 527 批）
============================================================================

## 这个接口解决什么

识别模型有两种跑法：

1. **服务器跑**（现在的网页/移动端）：图片上传 → Django 调 YOLO → 写 `DetectionHistory`；
2. **机器人跑**（本次新增）：ROS 2 节点在 Jetson / 树莓派上直接推理，只把
   **结果**（病害标识、置信度、可选原图）回传上来入库。

为什么不是"让机器人上传图片、由服务器再推理一遍"：

- 田间网络差，视频流回传不现实；
- 机器人侧本来就要实时出结果（要驱动喷头/导航），等服务器往返太慢；
- 服务器跑推理只适合"人工拍照上传"这种低频场景。

所以这里的定位是**结果入库**，不是推理服务。

## 鉴权

复用现有 **每设备一张** 的 `DeviceToken`（`Authorization: Token <token>` 或
`Bearer <token>`）。机器人上登录一次拿到 token，之后一直用它。

> 不要给机器人配管理员账号：它只需要"写自己那条识别记录"的权限。

## 请求体

同时接受 `application/json` 与 `multipart/form-data`（有原图时用后者更省内存）：

| 字段 | 必填 | 说明 |
|---|---|---|
| `disease_identifier` | 是 | 词条英文标识符（如 `apple_scab`），用于关联病害百科 |
| `disease_name` | 否 | 原始显示名，标识符匹配不上时兜底 |
| `confidence` | 否 | 0~1 的小数；超过 1 视为百分数会自动归一 |
| `image` | 否 | 原图（multipart 文件字段），≤ 8 MB |
| `image_base64` | 否 | 原图的 base64（JSON 场景用），≤ 8 MB |
| `crop_hint` | 否 | 作物名，帮助消歧（与网页端"所选作物"同一作用） |
| `source` | 否 | 机器人标识（如 `robot-01`），只写日志，便于排障 |
| `captured_at` | 否 | 采集时间（ISO 8601）；不传就用服务器当前时间 |

## 返回

```json
{
  "status": "success",
  "id": 123,
  "matched": true,
  "pest": {"id": 1, "name": "苹果黑星病", "english_identifier": "apple_scab"},
  "confidence": 0.93
}
```

`matched=false` 表示百科里没有对应词条 —— 记录仍然保存（和网页端行为一致），
机器人侧可以据此决定要不要提示人工复核。
"""

import base64
import binascii
import json
import logging

from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import DetectionHistory
from .pest_lookup import link_history
from .serializers import PestInfoListSerializer

logger = logging.getLogger(__name__)

#: 单张图片上限。与网页端 `UPLOAD_LIMIT`（5 MB）同量级，留一点余量给机器人侧的
#: 高分辨率截图；再大就说明客户端没做压缩，应当先压再传（田间流量很贵）。
MAX_IMAGE_BYTES = 8 * 1024 * 1024


def _decode_base64_image(raw: str) -> bytes:
    """解析 `data:image/jpeg;base64,...` 或纯 base64 串，返回原始字节。"""
    payload = raw.strip()
    if payload.startswith('data:'):
        _, _, payload = payload.partition(',')
    try:
        return base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError('image_base64 不是合法的 base64') from exc


def _normalize_confidence(raw):
    """把置信度归一成 0~1；无法解析返回 None（不因一个字段废掉整条记录）。"""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value > 1:  # 机器人侧可能直接传 93.0（百分数）
        value = value / 100.0
    return max(0.0, min(1.0, value))


def _looks_like_image(data: bytes) -> bool:
    """按文件头判断是不是 JPEG/PNG —— 防的是"随手传个 .txt 也存进 media"。"""
    return (
        data.startswith(b'\xff\xd8\xff')            # JPEG
        or data.startswith(b'\x89PNG\r\n\x1a\n')    # PNG
        or data.startswith(b'GIF8')                 # GIF（少用，但别硬拦）
        or data.startswith(b'RIFF') and data[8:12] == b'WEBP'
    )


class RosDetectionView(APIView):
    """机器人识别结果入库（`POST /api/ros/detection/`）"""

    parser_classes = [JSONParser, MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ros_detection'

    def post(self, request):
        data = request.data

        identifier = str(
            data.get('disease_identifier')
            or data.get('disease')
            or data.get('identifier')
            or ''
        ).strip()
        disease_name = str(data.get('disease_name') or data.get('name') or '').strip()
        if not identifier and not disease_name:
            return Response(
                {'error': '缺少 disease_identifier（词条英文标识符）'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        confidence = _normalize_confidence(data.get('confidence'))
        crop_hint = str(data.get('crop_hint') or '').strip()
        source = str(data.get('source') or '').strip()[:64]

        # ── 原图（可选）──────────────────────────────────────────────────
        image_bytes = b''
        upload = request.FILES.get('image')
        if upload is not None:
            if upload.size > MAX_IMAGE_BYTES:
                return Response(
                    {'error': f'图片超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB'},
                    status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )
            image_bytes = upload.read()
        elif data.get('image_base64'):
            try:
                image_bytes = _decode_base64_image(str(data['image_base64']))
            except ValueError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            if len(image_bytes) > MAX_IMAGE_BYTES:
                return Response(
                    {'error': f'图片超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB'},
                    status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )

        if image_bytes and not _looks_like_image(image_bytes):
            return Response(
                {'error': '原图不是 JPEG/PNG/WebP，已拒绝入库'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 采集时间（可选）──────────────────────────────────────────────
        captured_at = None
        if data.get('captured_at'):
            from django.utils.dateparse import parse_datetime

            captured_at = parse_datetime(str(data['captured_at']))
            if captured_at is None:
                return Response(
                    {'error': 'captured_at 需要 ISO 8601 格式，例如 2026-12-03T10:00:00+08:00'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ── 落库 ─────────────────────────────────────────────────────────
        from .models_model_version import ModelVersion

        history = DetectionHistory(
            model_version=ModelVersion.active(),
            user=request.user,
            detection_result=disease_name or identifier,
            confidence=confidence,
        )
        if image_bytes:
            from django.core.files.uploadedfile import SimpleUploadedFile

            suffix = '.png' if image_bytes.startswith(b'\x89PNG') else '.jpg'
            history.image.save(
                f'ros_{timezone.now():%Y%m%d_%H%M%S}_{request.user.pk}{suffix}',
                ContentFile(image_bytes),
                save=False,
            )
        history.save()

        # 时间戳：`timestamp` 是 auto_now_add，只能落库后再改（机器人离线补传时要用）
        if captured_at is not None:
            DetectionHistory.objects.filter(pk=history.pk).update(timestamp=captured_at)
            history.refresh_from_db()

        pest_info, strategy = link_history(
            history, identifier or disease_name, crop_hint=crop_hint,
        )

        logger.info(
            'ROS 识别入库 #%s：user=%s source=%s identifier=%s conf=%s matched=%s(%s)',
            history.id, request.user.pk, source or '-', identifier or disease_name,
            confidence, bool(pest_info), strategy,
        )

        payload = {
            'status': 'success',
            'id': history.id,
            'matched': bool(pest_info),
            'confidence': history.confidence,
            'captured_at': history.timestamp.isoformat() if history.timestamp else None,
        }
        if pest_info:
            payload['pest'] = {
                'id': pest_info.id,
                'name': pest_info.name,
                'name_en': pest_info.name_en,
                'english_identifier': pest_info.english_identifier,
            }
        return Response(payload, status=status.HTTP_201_CREATED)


class RosPestListView(APIView):
    """机器人侧拉取病害词条表（`GET /api/ros/pests/`）

    为什么单独给一个：机器人上通常没有浏览器，而且田间网络差，需要**一次拉全量**
    后离线使用（词条只有几十条，几十 KB）。返回字段与网页端列表接口一致，
    便于两边共用同一份数据结构的解析代码。
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ros_detection'

    def get(self, request):
        from .models import PestInfo

        queryset = PestInfo.objects.all().order_by('crop_type', 'name')
        serializer = PestInfoListSerializer(queryset, many=True, context={'request': request})
        return Response({
            'status': 'success',
            'count': len(serializer.data),
            'results': serializer.data,
        })


class PublicModelVersionView(APIView):
    """当前线上模型版本（`GET /api/model-version/`，匿名可读）

    为什么公开：页面要显示"识别模型 v1.3（2026-11-20，mAP50 91.5%）"——
    这属于系统透明度，不含任何敏感信息（权重文件本身当然不暴露）。
    """

    permission_classes = []
    throttle_classes = []

    def get(self, request):
        from .models_model_version import ModelVersion

        version = ModelVersion.active()
        if version is None:
            return Response({'status': 'success', 'registered': False, 'version': None})

        metrics = version.metrics or {}
        return Response({
            'status': 'success',
            'registered': True,
            'version': {
                'name': version.name,
                'trained_at': version.trained_at.isoformat() if version.trained_at else None,
                'class_count': len(version.classes or {}),
                'metrics': {
                    key: metrics.get(key)
                    for key in ('mAP50', 'mAP50-95', 'P', 'R', 'precision', 'recall')
                    if key in metrics
                },
            },
        })
