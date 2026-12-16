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
from .models import Feedback, PestInfo
from .models_audit import AdminAuditLog
from .models_threshold import ModelThreshold

User = get_user_model()

URL = '/api/admin/thresholds/'


class ThresholdDescribeTests(TestCase):
    def setUp(self):
        cache.clear()
        thresholds.invalidate()
        from .views_thresholds import invalidate_labels
        invalidate_labels()

    def tearDown(self):
        thresholds.invalidate()
        cache.clear()
        from .views_thresholds import invalidate_labels
        invalidate_labels()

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

    def test_token_coverage_matches_model_class_with_different_identifier(self):
        """模型类名与库里的标识符"写法不同"也要能匹配上（第 463 批）。

        线上踩到的两条：
        - `Orange___Haunglongbing_(Citrus_greening)` vs 库 `citrus_greening`
          （模型类名还把 Huanglongbing 拼成了 Haunglongbing）；
        - `Pepper,_bell___healthy` vs 库 `pepper_healthy`（库里没有 `bell`）。

        403 批之前这里自己写了一套归一化匹配 → 这两条永远匹配不上 → 阈值表显示英文，
        还误判成"词库缺失"，白导入了 6 条重复词条。现在统一走
        `pest_lookup.find_pest_info` 的词元覆盖规则。
        """
        from .models import PestInfo
        from .views_thresholds import invalidate_labels

        PestInfo.objects.create(
            name='柑橘黄龙病', crop_type='柑橘', english_identifier='citrus_greening',
        )
        PestInfo.objects.create(
            name='健康甜椒', crop_type='甜椒', english_identifier='pepper_healthy',
        )
        invalidate_labels()

        data = self.client_admin.get(URL).data
        by_id = {item['identifier']: item['label'] for item in data['items']}
        self.assertEqual(by_id['Orange___Haunglongbing_(Citrus_greening)'], '柑橘黄龙病')
        self.assertEqual(by_id['Pepper,_bell___healthy'], '健康甜椒')

    def test_every_class_has_a_chinese_label(self):
        """39 个类别**全部**要有中文名（第 456 批）。

        线上反馈：阈值表里还剩 8 行是英文（`Pepper, bell · Bacterial spot`、
        `Squash · Powdery mildew`、`Orange · Haunglongbing` …）—— 这些是词库里
        **没有词条**的类别。模型类别固定 39 个，所以用一张内置中文名表兜底。

        ⚠️ 测试库没有词库数据（`PestInfo` 为空），所以这里只断言**内置表覆盖的
        那几类**是中文；其余类别在生产由词库提供中文，见
        `test_labels_prefer_chinese_glossary_name`。
        """
        import re

        from .views_thresholds import CLASS_LABELS

        cjk = re.compile('[\u4e00-\u9fff]')
        data = self.client_admin.get(URL).data
        self.assertTrue(all(item['label'] for item in data['items']), '类别名不能为空')

        from .ai_service import AIService

        model_classes = set(AIService.class_names)
        expected = [key for key in CLASS_LABELS if key in model_classes]
        builtin = [item for item in data['items'] if item['identifier'] in CLASS_LABELS]
        #: 内置表里还有 `healthy_plant` / `no_leaf` 这类**合成结果**（不是模型类别），
        #: 它们不会出现在阈值表里，所以按交集算
        self.assertEqual(len(builtin), len(expected), '内置表里的模型类别都应出现在响应里')
        english_only = [i['identifier'] for i in builtin if not cjk.search(i['label'])]
        self.assertEqual(english_only, [], f'内置表里的类别仍显示英文：{english_only}')


    def test_glossary_absent_classes_use_builtin_names(self):
        """词库没有的那几类要有明确中文名（不是拼音、不是英文）。"""
        data = self.client_admin.get(URL).data
        by_id = {item['identifier']: item['label'] for item in data['items']}
        self.assertEqual(by_id['Orange___Haunglongbing_(Citrus_greening)'], '柑橘黄龙病')
        self.assertIn('白粉病', by_id['Squash___Powdery_mildew'])
        self.assertEqual(by_id['Pepper,_bell___healthy'], '健康甜椒')
        self.assertIn('二斑叶螨', by_id['Tomato___Spider_mites Two-spotted_spider_mite'])
        # 第 461 批校正：叶枯病是国内不用的直译，应为"大褐斑病"；Esca 通称"衰枯病"
        self.assertEqual(by_id['Grape___Leaf_blight_(Isariopsis_Leaf_Spot)'], '葡萄大褐斑病')
        self.assertIn('衰枯病', by_id['Grape___Esca_(Black_Measles)'])
        self.assertIn('疮痂病', by_id['Pepper,_bell___Bacterial_spot'])

    def test_label_en_never_duplicates_label(self):
        """副行只在"和主行不同"时才给 —— 否则页面会看到两遍同样的英文。"""
        data = self.client_admin.get(URL).data
        for item in data['items']:
            if item['label_en']:
                self.assertNotEqual(item['label_en'], item['label'], item['identifier'])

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


class DedupeImportedPestsTests(TestCase):
    """清理误导入的重复词条（第 463 批）。

    背景：453 那套"自己写的归一化匹配"把 8 个**本来就有词条**的类别误判成缺失，
    于是生成了导入表、导入出 6 条重复。这个命令按**已知的 6 个模型类名**清理，
    并用 `pest_lookup.find_pest_info` 找"原本那条"。
    """

    def setUp(self):
        from io import StringIO

        self.out = StringIO()
        self.admin = User.objects.create_user(username='dedupe_admin', password='pw123456')
        #: 用真正被导入过的类做样本：柑橘黄龙病那行在导入时被"同名同作物"拦下了，
        #: 不存在重复项，所以不能拿它测。
        self.original = PestInfo.objects.create(
            name='玉米尾孢叶斑病', crop_type='玉米', english_identifier='corn_gray_leaf_spot',
        )

    def test_dry_run_lists_candidate_without_deleting(self):
        from io import StringIO

        from django.core.management import call_command

        from .models import PestInfo

        dupe = PestInfo.objects.create(
            #: `PestInfo` 对 (name, crop_type) 有唯一约束 —— 导入时正是这条约束
            #: 拦下了"同名同作物"的行。所以这里用一个不同名字模拟"同病异名"的重复。
            name='玉米灰斑病（导入重复）', crop_type='玉米',
            english_identifier='Corn___Cercospora_leaf_spot Gray_leaf_spot',
        )
        buf = StringIO()
        call_command('dedupe_imported_pests', stdout=buf)
        self.assertIn('dry-run', buf.getvalue())
        self.assertTrue(PestInfo.objects.filter(pk=dupe.pk).exists(), 'dry-run 不能删')

    def test_apply_deletes_only_duplicate(self):
        from io import StringIO

        from django.core.management import call_command

        from .models import PestInfo

        dupe = PestInfo.objects.create(
            #: `PestInfo` 对 (name, crop_type) 有唯一约束 —— 导入时正是这条约束
            #: 拦下了"同名同作物"的行。所以这里用一个不同名字模拟"同病异名"的重复。
            name='玉米灰斑病（导入重复）', crop_type='玉米',
            english_identifier='Corn___Cercospora_leaf_spot Gray_leaf_spot',
        )
        call_command('dedupe_imported_pests', '--apply', stdout=StringIO())
        self.assertFalse(PestInfo.objects.filter(pk=dupe.pk).exists())
        self.assertTrue(PestInfo.objects.filter(pk=self.original.pk).exists(), '原词条不能被删')

    def test_skips_when_referenced_by_feedback(self):
        from io import StringIO

        from django.core.management import call_command

        from .models import PestInfo

        dupe = PestInfo.objects.create(
            #: `PestInfo` 对 (name, crop_type) 有唯一约束 —— 导入时正是这条约束
            #: 拦下了"同名同作物"的行。所以这里用一个不同名字模拟"同病异名"的重复。
            name='玉米灰斑病（导入重复）', crop_type='玉米',
            english_identifier='Corn___Cercospora_leaf_spot Gray_leaf_spot',
        )
        Feedback.objects.create(
            user=self.admin, category='recognition', is_correct=False,
            corrected_pest=dupe, suggestion='占位',
        )
        buf = StringIO()
        call_command('dedupe_imported_pests', '--apply', stdout=buf)
        self.assertTrue(PestInfo.objects.filter(pk=dupe.pk).exists(), '被引用时不能删')
        self.assertIn('引用', buf.getvalue())

    def test_prefer_imported_keeps_new_and_deletes_old(self):
        """反向模式：新导入的内容更全（剂量已补）时，保新删旧（第 464 批）。"""
        from io import StringIO

        from django.core.management import call_command

        from .models import PestInfo

        dupe = PestInfo.objects.create(
            name='玉米灰斑病（导入重复）', crop_type='玉米',
            english_identifier='Corn___Cercospora_leaf_spot Gray_leaf_spot',
        )
        call_command('dedupe_imported_pests', '--apply', '--prefer-imported',
                     stdout=StringIO())
        self.assertTrue(PestInfo.objects.filter(pk=dupe.pk).exists(), '新模式应保留新导入的')
        self.assertFalse(PestInfo.objects.filter(pk=self.original.pk).exists(),
                         '新模式应删掉旧的那条')
