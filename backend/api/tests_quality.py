"""识别质量指标（第 452 批）的接口测试。

## 钉住的口径

- 只统计**真实用户**（游客试用不计入，否则试用期一多，比例全被稀释）；
- 周按**自然周（周一起）**切，最后一格是本周；
- **未收录率** = `pest_info` 为空的识别 / 总数；
- **低置信率** 用 `thresholds` 现算（按当前阈值回看历史）；
- **纠错率** = 识别类反馈里 `is_correct=False` 的占比；
- 分母为 0 时比例返回 `None`（前端显示「—」），不要假装是 0%。
"""
import datetime as dt

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import thresholds
from .models import DetectionHistory, Feedback, PestInfo
from .models_threshold import ModelThreshold

User = get_user_model()

URL = '/api/admin/quality-metrics/'


class QualityMetricsTests(TestCase):
    def setUp(self):
        thresholds.invalidate()
        self.admin = User.objects.create_user(
            username='qm_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.plain = User.objects.create_user(username='qm_plain', password='pw123456')
        self.guest = User.objects.create_user(username='qm_guest')
        self.guest.is_guest = True
        self.guest.set_unusable_password()
        self.guest.save(update_fields=['is_guest', 'password'])

        self.pest = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='Tomato___Late_blight',
        )
        self.client_admin = APIClient()
        self.client_admin.force_authenticate(user=self.admin)

    def tearDown(self):
        thresholds.invalidate()

    def _detection(self, user, confidence, pest=None):
        return DetectionHistory.objects.create(
            user=user, image='detection_history/q.png', detection_result='番茄晚疫病',
            confidence=confidence, pest_info=pest,
        )

    def test_requires_full_admin(self):
        client = APIClient()
        client.force_authenticate(user=self.plain)
        self.assertEqual(client.get(URL).status_code, 403)

    def test_weekly_shape_and_current_week_last(self):
        data = self.client_admin.get(URL, {'weeks': 4}).data
        self.assertEqual(len(data['weeks']), 4)
        self.assertTrue(data['weeks'][-1]['is_current'])
        self.assertFalse(data['weeks'][0]['is_current'])
        # 周起点必须是周一
        start = dt.date.fromisoformat(data['weeks'][-1]['start'])
        self.assertEqual(start.weekday(), 0)

    def test_guest_detections_are_excluded(self):
        self._detection(self.plain, 0.9, self.pest)
        self._detection(self.guest, 0.2, self.pest)   # 游客：不该进统计
        data = self.client_admin.get(URL, {'weeks': 1}).data
        self.assertEqual(data['weeks'][0]['detections'], 1)

    def test_unmatched_and_low_confidence_rates(self):
        ModelThreshold.objects.create(identifier='Tomato___Late_blight', min_confidence=0.6)
        thresholds.invalidate()
        self._detection(self.plain, 0.9, self.pest)    # 匹配 + 高置信
        self._detection(self.plain, 0.4, self.pest)    # 匹配 + 低置信
        self._detection(self.plain, 0.95, None)        # 未收录

        row = self.client_admin.get(URL, {'weeks': 1}).data['weeks'][0]
        self.assertEqual(row['detections'], 3)
        self.assertEqual(row['unmatched'], 1)
        self.assertAlmostEqual(row['unmatched_rate'], round(1 / 3, 4))
        self.assertEqual(row['low_confidence'], 1)
        self.assertAlmostEqual(row['low_confidence_rate'], round(1 / 3, 4))

    def test_correction_rate_from_recognition_feedback(self):
        Feedback.objects.create(
            user=self.plain, category='recognition', is_correct=False,
            disease_name='番茄晚疫病', suggestion='错了',
        )
        Feedback.objects.create(
            user=self.plain, category='recognition', is_correct=True,
            disease_name='番茄晚疫病', suggestion='对了',
        )
        Feedback.objects.create(
            user=self.plain, category='suggestion', suggestion='希望加个夜间模式',
        )
        row = self.client_admin.get(URL, {'weeks': 1}).data['weeks'][0]
        self.assertEqual(row['feedback'], 2)          # 建议类不算
        self.assertEqual(row['feedback_wrong'], 1)
        self.assertAlmostEqual(row['correction_rate'], 0.5)

    def test_empty_week_reports_none_not_zero(self):
        row = self.client_admin.get(URL, {'weeks': 1}).data['weeks'][0]
        self.assertEqual(row['detections'], 0)
        self.assertIsNone(row['unmatched_rate'])
        self.assertIsNone(row['correction_rate'])


    def test_ops_tool_and_intent_reuse_same_numbers(self):
        """系统助手的 `get_quality_metrics` 必须和管理端算同一份（第 455 批）。

        否则会出现"页面说 12%、助手说 30%"这类最难查的不一致。
        """
        from .assistant.ops import intent, tools

        self._detection(self.plain, 0.9, self.pest)
        self._detection(self.plain, 0.5, None)

        result = tools.get_quality_metrics(weeks=1)
        self.assertTrue(result.ok)
        page = self.client_admin.get(URL, {'weeks': 1}).data

        self.assertEqual(result.data['totals']['detections'], page['totals']['detections'])
        self.assertEqual(result.data['totals']['unmatched_rate'],
                         page['totals']['unmatched_rate'])
        # 只回最近 4 周：明细太多会把上下文撑爆，问答也用不上
        self.assertLessEqual(len(result.data['recent_weeks']), 4)

        self.assertIn('quality', intent.detect('最近识别质量怎么样，低置信率多少'))

    def test_totals_match_weekly_sum(self):
        self._detection(self.plain, 0.9, self.pest)
        self._detection(self.plain, 0.5, None)
        data = self.client_admin.get(URL, {'weeks': 1}).data
        self.assertEqual(data['totals']['detections'], data['weeks'][0]['detections'])
        self.assertAlmostEqual(data['totals']['unmatched_rate'], round(1 / 2, 4))
