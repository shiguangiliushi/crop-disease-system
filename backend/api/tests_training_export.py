"""待训练集导出（第 451 批）的接口测试。

## 钉住四件事

1. **口径与 `Feedback.is_trainable` 一致**：识别纠错 + 用户说错了 + 给出正确类别；
   只说"错了"但没给正确类别的**不进**集合（对训练没有增量信息）；
2. 默认只导 `confirmed`，可用 `?verify_status=` 放开；
3. 产物与**管理命令同源**（`manifest.csv` + `dataset.yaml` + `images/` + `labels/`），
   接口只是把命令的输出打成 zip —— 不重写一份取样逻辑；
4. 导出属于"数据外带"，必须写审计日志 `feedback.export_training`。

## 为什么样本要带 DetectionHistory

命令取的是 **`detection.image`**（用户当时上传的那张图），不是 `feedback.image`。
所以一条可导出的反馈必须**关联一条识别记录且该记录有图** —— 这也解释了
为什么"有纠错反馈但导不出图片"时通常是 detection 被清理了。
"""
import csv
import io
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from .models import DetectionHistory, Feedback, PestInfo
from .models_audit import AdminAuditLog

User = get_user_model()

URL = '/api/feedback/training-export/'


class TrainingExportTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='te_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.plain = User.objects.create_user(username='te_plain', password='pw123456')

        self.right = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='Tomato___Late_blight',
        )

        self.sample = self._make_feedback(verify_status='confirmed', image_name='late.jpg')
        self.pending = self._make_feedback(verify_status='pending', image_name='pending.jpg')
        #: 只说"错了"、没给正确类别 → 不可训练
        self.no_correction = self._make_feedback(
            verify_status='confirmed', image_name='nocorrect.jpg', corrected=None,
        )

        self.client_admin = APIClient()
        self.client_admin.force_authenticate(user=self.admin)

    def _make_feedback(self, verify_status, image_name, corrected='default'):
        corrected_pest = self.right if corrected == 'default' else corrected
        detection = DetectionHistory.objects.create(
            user=self.plain,
            image=SimpleUploadedFile(image_name, b'\xff\xd8\xff\xd9', content_type='image/jpeg'),
            detection_result='Tomato Early blight',
            confidence=0.42,
        )
        return Feedback.objects.create(
            user=self.plain,
            category='recognition',
            detection=detection,
            is_correct=False,
            corrected_pest=corrected_pest,
            verify_status=verify_status,
            disease_name='Tomato Early blight',
            confidence=0.42,
            suggestion='识别错了，应该是晚疫病',
        )

    def _zip(self, response):
        return zipfile.ZipFile(io.BytesIO(response.content))

    def test_requires_permission(self):
        client = APIClient()
        client.force_authenticate(user=self.plain)
        self.assertEqual(client.get(URL).status_code, 403)

    def test_exports_confirmed_samples_only(self):
        response = self.client_admin.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertIn('zip', response['Content-Type'])
        archive = self._zip(response)
        names = archive.namelist()

        # 产物来自管理命令 export_feedback_dataset，接口只负责打包
        self.assertIn('manifest.csv', names)
        self.assertIn('dataset.yaml', names)
        self.assertIn('export-log.txt', names)

        images = [n for n in names if n.startswith('images/')]
        self.assertEqual(len(images), 1, '默认只导 confirmed，pending 不应进来')

        manifest = archive.read('manifest.csv').decode('utf-8-sig')
        self.assertIn('Tomato___Late_blight', manifest)

    def test_pending_can_be_included_explicitly(self):
        archive = self._zip(self.client_admin.get(URL, {'verify_status': 'all'}))
        images = [n for n in archive.namelist() if n.startswith('images/')]
        self.assertEqual(len(images), 2)

    def test_sample_without_correction_is_excluded(self):
        archive = self._zip(self.client_admin.get(URL, {'verify_status': 'all'}))
        manifest = archive.read('manifest.csv').decode('utf-8-sig')
        rows = list(csv.DictReader(io.StringIO(manifest)))
        ids = {str(row.get('feedback_id') or row.get('id')) for row in rows}
        self.assertNotIn(str(self.no_correction.id), ids)
        self.assertIn(str(self.sample.id), ids)

    def test_export_is_audited(self):
        self.client_admin.get(URL)
        log = AdminAuditLog.objects.filter(action='feedback.export_training').last()
        self.assertIsNotNone(log)
        self.assertEqual(log.actor_id, self.admin.id)
        self.assertIn('图片=', log.detail)
