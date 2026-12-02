"""认证事件留存测试（第 509 批）

安全评估要求"完整记录注册事件的 IP、设备、时间戳"，并"日志留存不少于 6 个月"。
这里钉住三件事：

1. 注册 / 登录成功 / 登录失败 / 锁定 **都**写一条 `AuthEvent`；
2. 事件里带 IP、User-Agent、设备标识（没有 MAC —— 浏览器拿不到）；
3. 管理端查询接口要 `USER_ADMIN` 能力，普通用户 403，且**没有任何写接口**。
"""
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models_auth_event import AuthEvent


def _captcha_fields(client):
    """注册要过图形验证码 —— 同 tests.py 的做法：走真实接口再从缓存读回明文。"""
    from django.core.cache import cache

    from .captcha import CACHE_PREFIX

    payload = client.get('/api/captcha/').data
    captcha_id = payload['captcha_id']
    record = cache.get(CACHE_PREFIX + captcha_id) or {}
    return {'captcha_id': captcha_id, 'captcha_code': record.get('code', '')}


class AuthEventRecordTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='zz_ae_admin', password='pw12345678', email='ae_admin@example.invalid', role='ADMIN')
        self.plain = User.objects.create_user(
            username='zz_ae_plain', password='pw12345678', role='USER',
            email='ae_plain@example.invalid')

    def tearDown(self):
        AuthEvent.objects.filter(username__startswith='zz_ae_').delete()
        get_user_model().objects.filter(username__startswith='zz_ae_').delete()

    def test_register_records_event_with_ip_and_ua(self):
        client = APIClient()
        fields = _captcha_fields(client)
        response = client.post('/api/register/', {
            'username': 'zz_ae_new', 'password': 'ZzStrong!2026',
            'email': 'zz_ae_new@example.invalid', **fields,
        }, format='json', REMOTE_ADDR='203.0.113.7', HTTP_USER_AGENT='pytest-agent/1.0',
            HTTP_X_DEVICE_ID='device-abc')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)

        event = AuthEvent.objects.filter(event='register', username='zz_ae_new').first()
        self.assertIsNotNone(event)
        self.assertEqual(event.ip, '203.0.113.7')
        self.assertEqual(event.user_agent, 'pytest-agent/1.0')
        self.assertEqual(event.device_id, 'device-abc')
        self.assertIsNotNone(event.created_at)

    def test_login_success_and_failure_are_recorded(self):
        client = APIClient()
        client.post('/api/login/', {'username': 'zz_ae_plain', 'password': 'pw12345678'},
                    format='json', REMOTE_ADDR='203.0.113.8', HTTP_USER_AGENT='ua-ok')
        self.assertTrue(AuthEvent.objects.filter(event='login_ok', username='zz_ae_plain').exists())

        client.post('/api/login/', {'username': 'zz_ae_plain', 'password': 'wrong-pass'},
                    format='json', REMOTE_ADDR='203.0.113.9', HTTP_USER_AGENT='ua-bad')
        bad = AuthEvent.objects.filter(event='login_fail', username='zz_ae_plain').first()
        self.assertIsNotNone(bad)
        self.assertEqual(bad.ip, '203.0.113.9')
        self.assertEqual(bad.detail, 'invalid_password')

    def test_lockout_is_recorded(self):
        client = APIClient()
        for _ in range(5):
            client.post('/api/login/', {'username': 'zz_ae_plain', 'password': 'nope'},
                        format='json', REMOTE_ADDR='203.0.113.10')
        self.assertTrue(AuthEvent.objects.filter(event='login_locked', username='zz_ae_plain').exists())


class AdminAuthEventApiTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='zz_ae2_admin', password='pw12345678', email='ae2_admin@example.invalid', role='ADMIN')
        self.plain = User.objects.create_user(
            username='zz_ae2_plain', password='pw12345678', role='USER',
            email='ae2_plain@example.invalid')
        AuthEvent.objects.create(username='zz_ae2_target', event='login_ok', ip='198.51.100.1')
        AuthEvent.objects.create(username='zz_ae2_target', event='login_fail', ip='198.51.100.2')

    def tearDown(self):
        AuthEvent.objects.filter(username__startswith='zz_ae2_').delete()
        get_user_model().objects.filter(username__startswith='zz_ae2_').delete()

    def test_requires_user_admin_capability(self):
        c_plain = APIClient(); c_plain.force_authenticate(user=self.plain)
        self.assertEqual(c_plain.get('/api/admin/auth-events/').status_code, status.HTTP_403_FORBIDDEN)

        c_admin = APIClient(); c_admin.force_authenticate(user=self.admin)
        response = c_admin.get('/api/admin/auth-events/?search=zz_ae2_target')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 2)

    def test_filter_by_event(self):
        c_admin = APIClient(); c_admin.force_authenticate(user=self.admin)
        response = c_admin.get('/api/admin/auth-events/?search=zz_ae2_target&event=login_fail')
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['ip'], '198.51.100.2')

    def test_api_is_read_only(self):
        c_admin = APIClient(); c_admin.force_authenticate(user=self.admin)
        self.assertEqual(c_admin.post('/api/admin/auth-events/', {}, format='json').status_code,
                         status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(c_admin.delete('/api/admin/auth-events/1/').status_code,
                         status.HTTP_404_NOT_FOUND)
