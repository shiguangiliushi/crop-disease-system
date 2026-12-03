"""逐叶汇总（leaves_summary）的测试（第 552 批）

要点：多叶图里整图分类常与逐叶结果矛盾，前端需要一句话结论。
这里钉住：计数正确、置信度加权、平票时的排序、异常输入不炸。
"""

from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .leaves import summarize_leaves
from .models import DetectionHistory


def _jpeg_bytes(width=320, height=240, color=(120, 160, 90)):
    buffer = BytesIO()
    Image.new('RGB', (width, height), color).save(buffer, format='JPEG')
    return buffer.getvalue()


def _leaf(identifier, disease, conf, status='success'):
    return {
        'detector_identifier': identifier,
        'detector_disease': disease,
        'detector_confidence': conf,
        'status': status,
    }


class SummarizeLeavesTests(TestCase):
    def test_empty_input(self):
        self.assertEqual(summarize_leaves([]), {'total': 0, 'top': None, 'items': []})
        self.assertEqual(summarize_leaves(None), {'total': 0, 'top': None, 'items': []})

    def test_counts_and_average_confidence(self):
        leaves = [
            _leaf('Tomato___Early_blight', '番茄早疫病', 0.9),
            _leaf('Tomato___Early_blight', '番茄早疫病', 0.8),
            _leaf('Grape___Black_rot', '葡萄黑腐病', 0.95),
        ]
        summary = summarize_leaves(leaves)

        self.assertEqual(summary['total'], 3)
        self.assertEqual(summary['top']['identifier'], 'Tomato___Early_blight')
        self.assertEqual(summary['top']['count'], 2)
        self.assertAlmostEqual(summary['top']['avg_confidence'], 0.85, places=4)
        self.assertEqual(summary['items'][1]['identifier'], 'Grape___Black_rot')

    def test_tie_broken_by_confidence(self):
        leaves = [
            _leaf('A___one', '甲', 0.6),
            _leaf('B___two', '乙', 0.9),
        ]
        # 平票（各 1 片）→ 平均置信度高的排前面
        self.assertEqual(summarize_leaves(leaves)['top']['identifier'], 'B___two')

    def test_skips_error_and_missing_identifier(self):
        leaves = [
            _leaf('Tomato___Late_blight', '番茄晚疫病', 0.7),
            _leaf('', '', 0.9, status='error'),
            {'detector_disease': '没有标识'},
        ]
        summary = summarize_leaves(leaves)
        self.assertEqual(summary['total'], 3, 'total 仍报告原始叶片数')
        self.assertEqual(len(summary['items']), 1)
        self.assertEqual(summary['top']['identifier'], 'Tomato___Late_blight')

    def test_non_numeric_confidence_treated_as_zero(self):
        leaves = [_leaf('X___one', '甲', 'n/a'), _leaf('Y___two', '乙', 0.5)]
        self.assertEqual(summarize_leaves(leaves)['top']['identifier'], 'Y___two')


@override_settings(DETECT_MODEL_PATH='/fake/best.pt')
class DetectApiLeavesSummaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username='zz_summary', password='pw12345678', role='USER',
            email='zz_summary@example.invalid')
        self.token = Token.objects.create(user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def tearDown(self):
        DetectionHistory.objects.filter(user__username='zz_summary').delete()
        get_user_model().objects.filter(username='zz_summary').delete()

    def _post(self):
        upload = SimpleUploadedFile('leaf.jpg', _jpeg_bytes(), content_type='image/jpeg')
        return self.client.post('/api/detect/', {'image': upload}, format='multipart')

    def test_summary_present_when_detector_finds_leaves(self):
        fake_service = type('S', (), {
            'model': object(),
            'predict': lambda self, f: {'status': 'success', 'disease': '葡萄黑腐病',
                                        'identifier': 'Grape___Black_rot', 'confidence': 0.9},
            'predict_leaves': lambda self, src, max_leaves=None: [
                _leaf('Tomato___Early_blight', '番茄早疫病', 0.93),
                _leaf('Tomato___Early_blight', '番茄早疫病', 0.87),
            ],
        })()

        with patch('api.views.get_ai_service', return_value=fake_service):
            response = self._post()

        self.assertEqual(response.status_code, 200, f'{response.status_code} {response.data}')
        self.assertIsNotNone(response.data.get('data'), f'data 为空：{response.data}')
        detection = response.data['data']['detection']
        # 整图结论仍然是整图模型给的（不被覆盖）
        self.assertEqual(detection['identifier'], 'Grape___Black_rot')
        summary = detection['leaves_summary']
        self.assertEqual(summary['top']['identifier'], 'Tomato___Early_blight')
        self.assertEqual(summary['top']['count'], 2)

    def test_summary_empty_when_no_leaves(self):
        fake_service = type('S', (), {
            'model': object(),
            'predict': lambda self, f: {'status': 'success', 'disease': '苹果黑星病',
                                        'identifier': 'Apple___Apple_scab', 'confidence': 0.9},
        })()

        with patch('api.views.get_ai_service', return_value=fake_service):
            response = self._post()

        summary = response.data['data']['detection']['leaves_summary']
        self.assertEqual(summary, {'total': 0, 'top': None, 'items': []})

    def test_history_serializer_exposes_summary(self):
        DetectionHistory.objects.create(
            user=self.user, image='detection_uploads/x.jpg', confidence=0.9,
            detection_result={'disease': '番茄早疫病', 'identifier': 'tomato_early_blight'},
            leaves=[_leaf('Tomato___Early_blight', '番茄早疫病', 0.9)],
        )
        response = self.client.get('/api/detection-history/')
        self.assertEqual(response.status_code, 200)
        item = response.data['data']['items'][0]
        self.assertEqual(item['leaves_summary']['top']['identifier'], 'Tomato___Early_blight')
