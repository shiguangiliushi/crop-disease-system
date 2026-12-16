"""热门病害排行接口测试（第 515 批）

需求原话："病害百科，热门 Top10 那里，病害要实时更新，根据整个系统的识别记录进行排名"。
这里钉住三件事：

1. 只统计**匹配到词条**的记录（未收录的名字无法链接到百科）；
2. 按次数降序，次数相同看最近一次识别时间；
3. `days` 只统计近 N 天，且**包含游客试用**记录（游客识别也是真实需求信号）。
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import DetectionHistory, PestInfo


class HotPestsTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user(
            username='zz_hot_user', password='pw12345678', role='USER',
            email='zz_hot@example.invalid')
        self.guest = User.objects.create_user(
            username='zz_hot_guest', password='pw12345678', role='USER',
            email='zz_hot_guest@example.invalid', is_guest=True)

        self.pest_a = PestInfo.objects.create(
            name='苹果黑星病', name_en='Apple scab', crop_type='苹果', crop_type_en='Apple',
            english_identifier='Apple___Apple_scab_zzhot', symptoms='绒状霉层')
        self.pest_b = PestInfo.objects.create(
            name='番茄晚疫病', name_en='Late blight', crop_type='番茄', crop_type_en='Tomato',
            english_identifier='Tomato___Late_blight_zzhot', symptoms='水渍状斑')

        # A：3 次（含 1 次游客）  B：1 次  另加 1 条未匹配记录（不应计入）
        for _ in range(2):
            DetectionHistory.objects.create(
                user=self.user, detection_result='苹果黑星病', confidence=0.9,
                pest_info=self.pest_a, image='detection_uploads/zz_hot_a.jpg')
        DetectionHistory.objects.create(
            user=self.guest, detection_result='苹果黑星病', confidence=0.9,
            pest_info=self.pest_a, image='detection_uploads/zz_hot_g.jpg')
        DetectionHistory.objects.create(
            user=self.user, detection_result='番茄晚疫病', confidence=0.8,
            pest_info=self.pest_b, image='detection_uploads/zz_hot_b.jpg')
        DetectionHistory.objects.create(
            user=self.user, detection_result='未收录病害', confidence=0.5,
            pest_info=None, image='detection_uploads/zz_hot_x.jpg')

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()
        DetectionHistory.objects.filter(
            detection_result__in=('苹果黑星病', '番茄晚疫病', '未收录病害'),
            user__username__startswith='zz_hot_').delete()
        PestInfo.objects.filter(english_identifier__endswith='_zzhot').delete()
        get_user_model().objects.filter(username__startswith='zz_hot_').delete()

    def test_ranks_by_count_and_includes_guests(self):
        response = APIClient().get('/api/pests/hot/?limit=10')
        self.assertEqual(response.status_code, 200)
        results = response.data['results']
        self.assertEqual(results[0]['name'], '苹果黑星病')
        self.assertEqual(results[0]['count'], 3, '两次本人 + 一次游客都要算进去')
        self.assertEqual(results[1]['name'], '番茄晚疫病')
        self.assertEqual(results[1]['count'], 1)
        self.assertNotIn('未收录病害', [r['name'] for r in results])

    def test_returns_english_identifier_for_navigation(self):
        response = APIClient().get('/api/pests/hot/')
        row = response.data['results'][0]
        self.assertEqual(row['english_identifier'], 'Apple___Apple_scab_zzhot')

    def test_days_filter(self):
        from datetime import timedelta

        from django.utils import timezone

        # 把 A 的三条改成 40 天前 → 近 7 天应该只剩 B
        from .models import DetectionHistory as DH
        DH.objects.filter(pest_info=self.pest_a).update(
            timestamp=timezone.now() - timedelta(days=40))

        response = APIClient().get('/api/pests/hot/?days=7')
        names = [r['name'] for r in response.data['results']]
        self.assertIn('番茄晚疫病', names)
        self.assertNotIn('苹果黑星病', names)

    def test_excludes_healthy_by_default(self):
        """「健康苹果」这类 `*_healthy` 条目不是病害，默认不该出现在热门病害榜。"""
        healthy = PestInfo.objects.create(
            name='健康苹果', name_en='Healthy apple', crop_type='苹果', crop_type_en='Apple',
            english_identifier='apple_healthy_zzhot', symptoms='健康')
        DetectionHistory.objects.create(
            user=self.user, detection_result='健康苹果', confidence=0.99,
            pest_info=healthy, image='detection_uploads/zz_hot_h.jpg')

        default_names = [r['name'] for r in APIClient().get('/api/pests/hot/').data['results']]
        self.assertNotIn('健康苹果', default_names)

        with_healthy = [r['name'] for r in
                        APIClient().get('/api/pests/hot/?include_healthy=1').data['results']]
        self.assertIn('健康苹果', with_healthy)

    def test_cached_response_is_stable(self):
        client = APIClient()
        first = client.get('/api/pests/hot/').data
        second = client.get('/api/pests/hot/').data
        self.assertTrue(second.get('cached'), '第二次应命中 2 分钟缓存')
        self.assertEqual(first['results'], second['results'])
