"""ROS 2 接入接口测试（第 527 批）

口径：
1. 没有 token → 401（机器人也得先登录拿 token）；
2. 正常回传 → 201 + 记录落库 + 关联到病害词条；
3. base64 图片能被识别成图片并落盘，传文本会被拒；
4. `captured_at` 能覆盖默认的 `auto_now_add`（离线补传场景）；
5. 词条表接口一次返回全量，便于机器人离线缓存。
"""

import base64
import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import DetectionHistory, PestInfo

# 1×1 像素的合法 PNG（用来验证"真的是图片才收"）
PNG_1PX = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)


class RosDetectionApiTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.robot = User.objects.create_user(
            username='zz_ros_robot', password='pw12345678', role='USER',
            email='zz_ros_robot@example.invalid')
        self.token = Token.objects.create(user=self.robot)
        self.pest = PestInfo.objects.create(
            name='苹果黑星病', name_en='Apple scab', crop_type='苹果', crop_type_en='Apple',
            english_identifier='apple_scab_zzros', symptoms='绒状霉层')

        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def tearDown(self):
        DetectionHistory.objects.filter(user__username__startswith='zz_ros_').delete()
        PestInfo.objects.filter(english_identifier__endswith='_zzros').delete()
        get_user_model().objects.filter(username__startswith='zz_ros_').delete()

    # ── 鉴权 ────────────────────────────────────────────────────────────
    def test_requires_token(self):
        anonymous = APIClient()
        response = anonymous.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzros', 'confidence': 0.9},
            format='json',
        )
        self.assertEqual(response.status_code, 401)

    # ── 正常回传 ────────────────────────────────────────────────────────
    def test_creates_history_and_links_pest(self):
        response = self.client.post(
            '/api/ros/detection/',
            {
                'disease_identifier': 'apple_scab_zzros',
                'confidence': 0.93,
                'crop_hint': '苹果',
                'source': 'robot-01',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.data['matched'])
        self.assertEqual(response.data['pest']['english_identifier'], 'apple_scab_zzros')

        history = DetectionHistory.objects.get(pk=response.data['id'])
        self.assertEqual(history.user_id, self.robot.id)
        self.assertAlmostEqual(history.confidence, 0.93, places=3)
        self.assertEqual(history.pest_info_id, self.pest.id)

    def test_confidence_percentage_is_normalized(self):
        response = self.client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzros', 'confidence': 93},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertAlmostEqual(response.data['confidence'], 0.93, places=3)

    def test_unknown_identifier_still_saves_record(self):
        response = self.client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'no_such_disease_zzros', 'confidence': 0.5},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data['matched'], '匹配不上也要保存，与网页端一致')

    def test_missing_identifier_is_rejected(self):
        response = self.client.post('/api/ros/detection/', {'confidence': 0.5}, format='json')
        self.assertEqual(response.status_code, 400)

    # ── 图片 ────────────────────────────────────────────────────────────
    def test_multipart_image_is_stored(self):
        upload = SimpleUploadedFile('frame.png', PNG_1PX, content_type='image/png')
        response = self.client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzros', 'confidence': 0.8, 'image': upload},
            format='multipart',
        )
        self.assertEqual(response.status_code, 201, response.content)
        history = DetectionHistory.objects.get(pk=response.data['id'])
        self.assertTrue(history.image, '原图应当落盘')

    def test_base64_image_is_accepted(self):
        payload = 'data:image/png;base64,' + base64.b64encode(PNG_1PX).decode()
        response = self.client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzros', 'image_base64': payload},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_non_image_bytes_are_rejected(self):
        response = self.client.post(
            '/api/ros/detection/',
            {
                'disease_identifier': 'apple_scab_zzros',
                'image_base64': base64.b64encode(b'not an image at all').decode(),
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_invalid_base64_is_rejected(self):
        response = self.client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzros', 'image_base64': '!!!not-base64!!!'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    # ── 离线补传 ────────────────────────────────────────────────────────
    def test_captured_at_overrides_auto_now_add(self):
        response = self.client.post(
            '/api/ros/detection/',
            {
                'disease_identifier': 'apple_scab_zzros',
                'captured_at': '2026-01-02T03:04:05+00:00',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        history = DetectionHistory.objects.get(pk=response.data['id'])
        self.assertEqual(history.timestamp.year, 2026)
        self.assertEqual(history.timestamp.month, 1)
        self.assertEqual(history.timestamp.day, 2)

    def test_bad_captured_at_is_rejected(self):
        response = self.client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzros', 'captured_at': '昨天'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    # ── 词条表 ──────────────────────────────────────────────────────────
    def test_pest_list_returns_all_entries(self):
        response = self.client.get('/api/ros/pests/')
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.data['count'], 1)
        names = [row['english_identifier'] for row in response.data['results']]
        self.assertIn('apple_scab_zzros', names)
