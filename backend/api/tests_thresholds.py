"""置信度阈值（第 450 批）的接口与语义测试。

## 钉住三件事

1. **默认值兜底**：没配置的类别用 `AI_MIN_CONFIDENCE`，`is_custom=False`；
2. **保存即生效**：PUT 之后缓存立刻失效（不是等 60 秒），且把值改回默认等于删除覆盖；
3. **必须留痕**：每次真的改了值都要写一条 `model.threshold_update` 审计日志，
   并且 detail 里能看出"哪一类从多少改到多少"。

阈值**不丢结果**（只标 `low_confidence`）这件事在 `api/thresholds.py` 的
docstring 里说明，这里用 `describe()` 直接钉住。
"""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from . import thresholds
from .ai_service import AIService
from .models_audit import AdminAuditLog
from .models_threshold import ModelThreshold

User = get_user_model()

URL = '/api/admin/thresholds/'


class ThresholdDescribeTests(TestCase):
    def setUp(self):
        cache.clear()
        thresholds.invalidate()

    def tearDown(self):
        thresholds.invalidate()
        cache.clear()

    def test_default_applies_when_not_configured(self):
        self.assertEqual(thresholds.threshold_for('Apple___Apple_scab'),
                         thresholds.default_min_confidence())

    def test_low_confidence_flag(self):
        ModelThreshold.objects.create(identifier='Tomato___Late_blight', min_confidence=0.6)
        thresholds.invalidate()
        low = thresholds.describe('Tomato___Late_blight', 0.42)
        self.assertEqual(low['threshold'], 0.6)
        self.assertTrue(low['low_confidence'])
        high = thresholds.describe('Tomato___Late_blight', 0.81)
        self.assertFalse(high['low_confidence'])

    def test_confidence_given_as_percent_is_tolerated(self):
        """历史数据里 0~100 与 0~1 两种量纲都出现过。"""
        ModelThreshold.objects.create(identifier='Tomato___Late_blight', min_confidence=0.6)
        thresholds.invalidate()
        self.assertFalse(thresholds.describe('Tomato___Late_blight', 81)['low_confidence'])


class AdminThresholdApiTests(TestCase):
    def setUp(self):
        cache.clear()
        thresholds.invalidate()
        self.admin = User.objects.create_user(
            username='th_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.plain = User.objects.create_user(username='th_plain', password='pw123456')
        self.client_admin = APIClient()
        self.client_admin.force_authenticate(user=self.admin)
        self.client_plain = APIClient()
        self.client_plain.force_authenticate(user=self.plain)

    def tearDown(self):
        thresholds.invalidate()
        cache.clear()

    def test_get_lists_all_model_classes_with_defaults(self):
        data = self.client_admin.get(URL).data
        self.assertEqual(len(data['items']), len(AIService.class_names))
        self.assertGreaterEqual(data['default'], 0)
        self.assertTrue(all(item['is_custom'] is False for item in data['items']))

    def test_labels_prefer_chinese_glossary_name(self):
        """类别名要显示中文（第 453 批）。

        线上反馈：阈值表里全是 `Tomato · Late blight`，管理员认不出哪个是哪个。
        词库里有 `english_identifier='tomato_late_blight'` → 显示「番茄晚疫病」；
        词库没有的（如 Background）用内置中文名；都没有才退回英文类名。
        """
        from .models import PestInfo

        PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
        )
        data = self.client_admin.get(URL).data
        by_id = {item['identifier']: item for item in data['items']}

        self.assertEqual(by_id['Tomato___Late_blight']['label'], '番茄晚疫病')
        # 英文类名仍然保留在 label_en 里（排查模型问题时要看原始类名）
        self.assertEqual(by_id['Tomato___Late_blight']['label_en'], 'Tomato · Late blight')

        background = by_id['Background_without_leaves']
        self.assertEqual(background['label'], '背景（无叶片）')

        # 词库与内置表都没有的类别：退回英文，不能空白
        unmatched = [i for i in data['items'] if i['identifier'] not in (
            'Tomato___Late_blight', 'Background_without_leaves',
        )]
        self.assertTrue(unmatched)
        self.assertTrue(all(item['label'] for item in unmatched))

    def test_put_sets_value_and_takes_effect_immediately(self):
        resp = self.client_admin.put(
            URL, {'items': [{'identifier': 'Tomato___Late_blight', 'min_confidence': 0.55}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['changed'], 1)
        row = ModelThreshold.objects.get(identifier='Tomato___Late_blight')
        self.assertAlmostEqual(row.min_confidence, 0.55)
        # 缓存必须已失效 → 立刻生效
        self.assertAlmostEqual(thresholds.threshold_for('Tomato___Late_blight'), 0.55)

    def test_put_back_to_default_removes_override(self):
        ModelThreshold.objects.create(identifier='Apple___Black_rot', min_confidence=0.7)
        thresholds.invalidate()
        resp = self.client_admin.put(
            URL, {'items': [{'identifier': 'Apple___Black_rot',
                             'min_confidence': thresholds.default_min_confidence()}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(ModelThreshold.objects.filter(identifier='Apple___Black_rot').exists())

    def test_put_rejects_out_of_range(self):
        resp = self.client_admin.put(
            URL, {'items': [{'identifier': 'Apple___Black_rot', 'min_confidence': 1.7}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_put_writes_audit_log(self):
        self.client_admin.put(
            URL, {'items': [{'identifier': 'Tomato___Late_blight', 'min_confidence': 0.5}]},
            format='json',
        )
        log = AdminAuditLog.objects.filter(action='model.threshold_update').last()
        self.assertIsNotNone(log)
        self.assertIn('Tomato', log.detail)
        self.assertEqual(log.actor_id, self.admin.id)

    def test_no_change_writes_no_audit(self):
        before = AdminAuditLog.objects.count()
        resp = self.client_admin.put(
            URL, {'items': [{'identifier': 'Tomato___Late_blight',
                             'min_confidence': thresholds.default_min_confidence()}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['changed'], 0)
        self.assertEqual(AdminAuditLog.objects.count(), before)

    def test_requires_full_admin(self):
        self.assertEqual(self.client_plain.get(URL).status_code, 403)
        self.assertEqual(
            self.client_plain.put(
                URL, {'items': [{'identifier': 'Apple___Black_rot', 'min_confidence': 0.5}]},
                format='json',
            ).status_code,
            403,
        )
