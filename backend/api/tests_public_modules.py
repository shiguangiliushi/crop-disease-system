"""
第 639 批：公开内容模块的服务端开关测试。

背景：前端 `VITE_FEATURE_*` 隐藏入口后，`/api/forums/*`、`/api/news/*` 仍能匿名读取
（637/638 实测）。这里验证服务端闸门：
- 关闭时：匿名 / 普通登录用户 → 404；管理员（is_staff）仍可读（后台管理要能用）；
- 开启时：公开接口恢复；
- 默认（测试环境 DJANGO_DEBUG 未显式关闭）保持开启，不影响既有 1783 条测试；
- 新闻订阅、用户资料页的帖子/评论接口也跟着对应模块一起开关。
"""
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import CustomUser
from .public_modules import public_module_enabled


class PublicModuleGateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.regular = CustomUser.objects.create_user(username='gate_regular', password='x')
        cls.staff = CustomUser.objects.create_user(username='gate_staff', password='x', is_staff=True)

    def setUp(self):
        self.anon = APIClient()
        self.user_client = APIClient()
        self.user_client.force_authenticate(self.regular)
        self.staff_client = APIClient()
        self.staff_client.force_authenticate(self.staff)

    # ── 论坛 ────────────────────────────────────────────────────────────
    @override_settings(PUBLIC_FORUM_ENABLED=False)
    def test_forum_closed_blocks_anon_and_regular_but_allows_staff(self):
        public_paths = [
            '/api/forums/boards/',
            '/api/forums/posts/',
            f'/api/users/{self.regular.id}/comments/',
            '/api/users/me/posts/',
        ]
        for path in public_paths:
            self.assertEqual(self.anon.get(path).status_code, 404, f'anon {path}')
            self.assertEqual(self.user_client.get(path).status_code, 404, f'regular {path}')

        # 管理员仍可进入后台管理所需的接口
        self.assertEqual(self.staff_client.get('/api/forums/boards/').status_code, 200)
        self.assertEqual(self.staff_client.get('/api/forums/posts/').status_code, 200)
        self.assertEqual(self.staff_client.get('/api/users/me/posts/').status_code, 200)
        self.assertEqual(self.staff_client.get(f'/api/users/{self.regular.id}/comments/').status_code, 200)

        # 关闭时普通用户也不能写（不能靠直连 API 发帖/评论）
        self.assertEqual(self.user_client.post('/api/forums/posts/', {'title': 'x', 'content': 'y', 'board': 1}).status_code, 404)
        self.assertEqual(self.anon.post('/api/forums/posts/', {'title': 'x', 'content': 'y', 'board': 1}).status_code, 404)

    @override_settings(PUBLIC_FORUM_ENABLED=True)
    def test_forum_open_restores_public_read(self):
        self.assertEqual(self.anon.get('/api/forums/boards/').status_code, 200)
        self.assertEqual(self.anon.get('/api/forums/posts/').status_code, 200)
        self.assertEqual(self.user_client.get('/api/users/me/posts/').status_code, 200)

    # ── 新闻 ────────────────────────────────────────────────────────────
    @override_settings(PUBLIC_NEWS_ENABLED=False)
    def test_news_closed_blocks_anon_and_regular_but_allows_staff(self):
        for client, label in ((self.anon, 'anon'), (self.user_client, 'regular')):
            self.assertEqual(client.get('/api/news/').status_code, 404, label)
            self.assertEqual(client.get('/api/news/?page_size=2').status_code, 404, label)

        self.assertEqual(self.staff_client.get('/api/news/').status_code, 200)
        # 新闻订阅接口跟随新闻模块：普通用户关闭期间不能订阅
        self.assertEqual(self.user_client.get('/api/news-subscriptions/').status_code, 404)
        self.assertEqual(self.staff_client.get('/api/news-subscriptions/').status_code, 200)

    @override_settings(PUBLIC_NEWS_ENABLED=True)
    def test_news_open_restores_public_read(self):
        self.assertEqual(self.anon.get('/api/news/').status_code, 200)

    # ── 专家咨询 ────────────────────────────────────────────────────────
    @override_settings(PUBLIC_CONSULT_ENABLED=False)
    def test_consult_closed_blocks_anon_and_regular_but_allows_staff(self):
        for path in ('/api/consult/questions/', '/api/consult/experts/'):
            self.assertEqual(self.user_client.get(path).status_code, 404, f'regular {path}')
            self.assertEqual(self.anon.get(path).status_code, 404, f'anon {path}')
            self.assertEqual(self.staff_client.get(path).status_code, 200, f'staff {path}')

    @override_settings(PUBLIC_CONSULT_ENABLED=True)
    def test_consult_open_restores_authenticated_read(self):
        self.assertEqual(self.user_client.get('/api/consult/questions/').status_code, 200)
        self.assertEqual(self.user_client.get('/api/consult/experts/').status_code, 200)

    # ── 默认值 / 未知模块 ───────────────────────────────────────────────
    def test_modules_are_open_by_default_in_test_settings(self):
        # 测试环境未显式关 DJANGO_DEBUG，默认开启；否则既有 1783 条测试会大片失败
        self.assertTrue(public_module_enabled('forum'))
        self.assertTrue(public_module_enabled('news'))
        self.assertTrue(public_module_enabled('consult'))
        self.assertEqual(self.anon.get('/api/forums/boards/').status_code, 200)
        self.assertEqual(self.anon.get('/api/news/').status_code, 200)

    @override_settings(PUBLIC_FORUM_ENABLED=False)
    def test_unknown_module_is_closed(self):
        self.assertFalse(public_module_enabled('typo'))
        self.assertFalse(public_module_enabled(''))
