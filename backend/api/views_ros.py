"""ROS 2 机器人接入：识别结果回传入库。

    POST /api/ros/detection/   回传一条识别结果（可带原图）
    GET  /api/ros/pests/       全量词条，供机器人离线缓存

推理在机器人本地完成，服务器只负责入库与关联百科词条 —— 田间回传视频流不现实。
鉴权复用每设备 Token；`captured_at` 可覆盖入库时间，供断网补传。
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
