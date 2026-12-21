"""
第 641 批：农技资讯数据订正（可重复）、发布约束与示例命令测试。

背景（2026-12-21 线上核对）：
- 640 批只把改动一次性写进生产库；仓库没有种子/迁移 → 次日线上出现状态互换：
  旧文 20/22/27 又已发布、自有 28/29/30 变成草稿；
- 修复需要：幂等数据订正（migration + management command）、公开口径约束、示例命令不再冒充真实机构。
"""
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .agri_info_content import (
    AGRI_INFO_ARTICLES,
    AGRI_SOURCE,
    PUBLIC_NEWS_CATEGORIES,
    apply_agri_info_fix,
)
from .models import CustomUser, News, PestInfo


def seed_titles():
    return [a['title'] for a in AGRI_INFO_ARTICLES]


def make_news(title, source='农业农村部', category='policy', published=True, **extra):
    return News.objects.create(
        title=title,
        content=extra.pop('content', '<p>测试正文，仅供第 641 批数据订正测试使用。</p>'),
        category=category,
        source=source,
        is_published=published,
        **extra,
    )


class AgriInfoCorrectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pest = PestInfo.objects.filter(name='苹果黑腐病').first()
        if cls.pest is None:
            cls.pest = PestInfo.objects.create(
                name='苹果黑腐病', crop_type='苹果', english_identifier='Apple___Black_rot_641',
            )

    def setUp(self):
        # 0096 数据迁移会在测试库种入 3 篇自有内容；本类要模拟"旧状态/半改坏状态"，先清空
        News.objects.all().delete()

    def test_fix_unpublishes_legacy_and_publishes_three_inhouse(self):
        old_a = make_news('旧闻 A：政策解读', source='农业农村部', category='policy')
        old_b = make_news('旧闻 B：绿色防控新技术', source='全国农业技术推广服务中心', category='tech')
        old_c = make_news('旧闻 C：水产养殖通知', source='农业农村部渔业渔政管理局', category='notice')
        old_d = make_news('旧闻 D：气象周报', source='中国气象局', category='report', published=False)
        # 模拟 640 批次日被改坏的状态：3 篇自有内容都变成草稿
        for art in AGRI_INFO_ARTICLES:
            make_news(art['title'], source=AGRI_SOURCE, category=art['category'], published=False, content='<p>旧内容</p>')

        summary = apply_agri_info_fix(News, PestModel=PestInfo, UserModel=CustomUser)
        self.assertFalse(summary['dry_run'])
        published = list(News.objects.filter(is_published=True))
        self.assertEqual({n.title for n in published}, set(seed_titles()))
        for n in published:
            self.assertEqual(n.source, AGRI_SOURCE)
            self.assertIn(n.category, PUBLIC_NEWS_CATEGORIES)
            self.assertEqual(n.external_url, '')
        for old in (old_a, old_b, old_c, old_d):
            old.refresh_from_db()
            self.assertFalse(old.is_published, old.title)
            self.assertFalse(old.is_featured)
        # 旧记录只下架不删除
        self.assertEqual(News.objects.count(), 7)

        core = News.objects.get(title='苹果黑腐病冬季清园与生长季防治要点')
        self.assertTrue(core.is_featured)
        self.assertIn('冬季清园', core.content)
        self.assertIn('农药标签', core.content)
        self.assertTrue(core.related_pests.filter(pk=self.pest.pk).exists())
        self.assertFalse(News.objects.get(title='「农技资讯」栏目说明').is_featured)

        # 幂等：重复执行不新增、不改变已发布集合，也不会把已下架旧文放回来
        before_count = News.objects.count()
        before_pks = sorted(News.objects.values_list('pk', flat=True))
        summary2 = apply_agri_info_fix(News, PestModel=PestInfo, UserModel=CustomUser)
        self.assertEqual(News.objects.count(), before_count)
        self.assertEqual(sorted(News.objects.values_list('pk', flat=True)), before_pks)
        self.assertEqual(summary2['created'], [])
        self.assertEqual({n.title for n in News.objects.filter(is_published=True)}, set(seed_titles()))
        self.assertEqual({n.pk for n in News.objects.filter(is_published=False)}, {old_a.pk, old_b.pk, old_c.pk, old_d.pk})

    def test_dry_run_does_not_write(self):
        old = make_news('旧闻 DRY', source='农业农村部', category='policy')
        summary = apply_agri_info_fix(News, PestModel=PestInfo, UserModel=CustomUser, dry_run=True)
        self.assertTrue(summary['dry_run'])
        old.refresh_from_db()
        self.assertTrue(old.is_published)  # dry-run 不改库
        self.assertEqual(News.objects.filter(title__in=seed_titles()).count(), 0)

    @override_settings(PUBLIC_NEWS_ENABLED=True, NEWS_AGRI_ONLY_PUBLIC=True)
    def test_public_api_after_fix_returns_only_three(self):
        old = make_news('旧闻 API 政策', source='农业农村部', category='policy')
        make_news('旧闻 API 通知', source='农业农村部渔业渔政管理局', category='notice')
        apply_agri_info_fix(News, PestModel=PestInfo, UserModel=CustomUser)

        anon = APIClient()
        resp = anon.get('/api/news/?page_size=20')
        self.assertEqual(resp.status_code, 200)
        rows = resp.json().get('results', [])
        self.assertEqual({r['title'] for r in rows}, set(seed_titles()))
        self.assertEqual(len(rows), 3)
        self.assertEqual(anon.get(f'/api/news/{old.pk}/').status_code, 404)
        core = News.objects.get(title='苹果黑腐病冬季清园与生长季防治要点')
        self.assertEqual(anon.get(f'/api/news/{core.pk}/').status_code, 200)


class NewsAgriOnlyGateTests(TestCase):
    def setUp(self):
        News.objects.all().delete()

    @override_settings(PUBLIC_NEWS_ENABLED=True, NEWS_AGRI_ONLY_PUBLIC=True)
    def test_public_read_hides_noncompliant_published_rows_but_staff_sees_all(self):
        ok_tech = make_news('自有科普文章', source=AGRI_SOURCE, category='tech')
        ok_notice = make_news('自有平台公告', source=AGRI_SOURCE, category='notice')
        bad_ext = make_news('外部来源技术文', source='全国农业技术推广服务中心', category='tech')
        bad_cat = make_news('政策类文章', source=AGRI_SOURCE, category='policy')
        bad_market = make_news('行情类文章', source=AGRI_SOURCE, category='market')

        anon = APIClient()
        resp = anon.get('/api/news/?page_size=20')
        self.assertEqual(resp.status_code, 200)
        rows = resp.json().get('results', [])
        self.assertEqual({r.get('id', r.get('pk')) for r in rows}, {ok_tech.pk, ok_notice.pk})
        self.assertEqual(anon.get(f'/api/news/{ok_tech.pk}/').status_code, 200)
        for bad in (bad_ext, bad_cat, bad_market):
            self.assertEqual(anon.get(f'/api/news/{bad.pk}/').status_code, 404, bad.title)

        staff = CustomUser.objects.create_user(username='gate_staff_641', password='x', is_staff=True)
        staff_client = APIClient()
        staff_client.force_authenticate(staff)
        staff_rows = staff_client.get('/api/news/?page_size=20').json().get('results', [])
        self.assertEqual({r.get('id', r.get('pk')) for r in staff_rows}, {ok_tech.pk, ok_notice.pk, bad_ext.pk, bad_cat.pk, bad_market.pk})
        self.assertEqual(staff_client.get(f'/api/news/{bad_ext.pk}/').status_code, 200)

    @override_settings(PUBLIC_NEWS_ENABLED=True, NEWS_AGRI_ONLY_PUBLIC=True)
    def test_publishing_noncompliant_content_is_rejected_but_drafts_and_allowed_pass(self):
        staff = CustomUser.objects.create_user(username='gate_editor_641', password='x', is_staff=True)
        client = APIClient()
        client.force_authenticate(staff)

        def payload(title, source, category, published=True):
            return {
                'title': title, 'content': '<p>这是用于校验发布约束的测试正文内容，长度足够。</p>',
                'source': source, 'category': category, 'is_published': published,
            }

        r1 = client.post('/api/news/', payload('外部来源发布拦截', '农业农村部', 'tech'), format='json')
        self.assertEqual(r1.status_code, 400, r1.content[:200])
        r2 = client.post('/api/news/', payload('政策分类发布拦截', AGRI_SOURCE, 'policy'), format='json')
        self.assertEqual(r2.status_code, 400, r2.content[:200])
        self.assertEqual(News.objects.filter(title__in=['外部来源发布拦截', '政策分类发布拦截']).count(), 0)

        r3 = client.post('/api/news/', payload('外部来源可存草稿', '农业农村部', 'policy', published=False), format='json')
        self.assertEqual(r3.status_code, 201, r3.content[:200])
        draft = News.objects.get(title='外部来源可存草稿')
        self.assertFalse(draft.is_published)

        r4 = client.post('/api/news/', payload('自有允许发布文章', AGRI_SOURCE, 'tech'), format='json')
        self.assertEqual(r4.status_code, 201, r4.content[:200])
        self.assertTrue(News.objects.get(title='自有允许发布文章').is_published)


class SampleNewsCommandTests(TestCase):
    def setUp(self):
        News.objects.all().delete()

    def test_sample_news_is_clearly_marked_demo_with_virtual_source(self):
        call_command('add_sample_news', force=True, stdout=StringIO())
        rows = list(News.objects.all())
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(n.title.startswith('【示例】') for n in rows))
        self.assertTrue(all(n.source == '示例来源（本站演示数据）' for n in rows))
        self.assertTrue(all(n.content.startswith('【示例内容·非真实资讯】') for n in rows))
        self.assertTrue(all(n.category in PUBLIC_NEWS_CATEGORIES for n in rows))
        for real in ('农业农村部', '中国农业科学院', '全国农业技术推广服务中心', '中国气象局'):
            self.assertFalse(any(real in (n.source or '') or real in n.content for n in rows), real)

    @override_settings(DEBUG=False)
    def test_sample_news_refuses_production_without_force(self):
        with self.assertRaises(CommandError):
            call_command('add_sample_news', stdout=StringIO())
        self.assertEqual(News.objects.count(), 0)
