"""识别记录 → 训练样本（第 471 批）的接口测试。

## 背景

"badcase 回流"的最后一段一直缺着：管理员在识别记录里看到一条明显错的样本，
却没地方标注 —— 只能等用户去反馈页点"识别错了"。

`POST /api/admin/detections/<id>/label/` 补上这段，两条口径必须钉住：

1. **标"错了"必须给正确类别** —— 只说错了不说对的是什么，对训练没有增量信息
   （与 `Feedback.is_trainable` 一致）；
2. **标"对了"不进训练集**（`verify_status='rejected'`），但会进质量统计。

另外：同一条识别记录只保留**一条**样本，重复标注是更新而不是追加。
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import DetectionHistory, Feedback, PestInfo

User = get_user_model()


class DetectionLabelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='dl_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.plain = User.objects.create_user(username='dl_plain', password='pw123456')
        self.correct = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
        )
        self.detection = DetectionHistory.objects.create(
            user=self.plain, image='detection_history/x.png',
            detection_result='番茄早疫病', confidence=0.42,
        )
        self.client_admin = APIClient()
        self.client_admin.force_authenticate(user=self.admin)
        self.url = f'/api/admin/detections/{self.detection.id}/label/'

    def test_requires_full_admin(self):
        client = APIClient()
        client.force_authenticate(user=self.plain)
        resp = client.post(self.url, {'is_correct': True}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_wrong_requires_corrected_pest(self):
        resp = self.client_admin.post(self.url, {'is_correct': False}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('正确类别', resp.data['detail'])
        self.assertFalse(Feedback.objects.exists())

    def test_wrong_with_correction_enters_training_set(self):
        resp = self.client_admin.post(
            self.url, {'is_correct': False, 'corrected_pest_id': self.correct.id},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['trainable'])

        sample = Feedback.objects.get(detection=self.detection)
        self.assertFalse(sample.is_correct)
        self.assertEqual(sample.verify_status, 'confirmed')
        self.assertEqual(sample.corrected_pest_id, self.correct.id)
        #: 记录的是**模型当时的**结论与置信度，不是管理员填的
        self.assertEqual(sample.disease_name, '番茄早疫病')
        self.assertAlmostEqual(sample.confidence, 0.42)

    def test_correct_label_is_not_trainable(self):
        resp = self.client_admin.post(self.url, {'is_correct': True}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data['trainable'])

        sample = Feedback.objects.get(detection=self.detection)
        self.assertEqual(sample.verify_status, 'rejected')
        self.assertIsNone(sample.corrected_pest_id)

    def test_relabel_updates_instead_of_duplicating(self):
        self.client_admin.post(
            self.url, {'is_correct': False, 'corrected_pest_id': self.correct.id},
            format='json',
        )
        resp = self.client_admin.post(self.url, {'is_correct': True}, format='json')
        self.assertFalse(resp.data['created'])
        self.assertEqual(Feedback.objects.filter(detection=self.detection).count(), 1)

    def test_missing_detection_returns_404(self):
        resp = self.client_admin.post('/api/admin/detections/999999/label/',
                                      {'is_correct': True}, format='json')
        self.assertEqual(resp.status_code, 404)
