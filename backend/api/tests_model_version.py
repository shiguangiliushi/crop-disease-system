"""模型版本登记的测试（第 528 批）

钉住四件事：
1. 数据库层面"只能有一个线上版本"（并发/误操作都不会出现两行 True）；
2. 同名登记是**更新**而不是报错；
3. **标签映射变了时拒绝激活**（防类别错位，这是这张表存在的主要理由）；
4. 识别记录会写上当时的线上版本，换版本后老记录保持不变。
"""

import json
import os
import tempfile

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import DetectionHistory, PestInfo
from .models_model_version import ModelVersion


class ModelVersionTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        ModelVersion.objects.all().delete()

    def tearDown(self):
        ModelVersion.objects.all().delete()

    def _register(self, name, *, classes=None, activate=False, metrics=None, force=False):
        with tempfile.TemporaryDirectory() as tmp:
            classes_path = ''
            if classes is not None:
                classes_path = os.path.join(tmp, 'classes.json')
                with open(classes_path, 'w', encoding='utf-8') as fh:
                    json.dump(classes, fh)
            kwargs = {'name': name, 'classes_json': classes_path}
            if activate:
                kwargs['activate'] = True
            if force:
                kwargs['force'] = True
            if metrics is not None:
                metrics_path = os.path.join(tmp, 'metrics.json')
                with open(metrics_path, 'w', encoding='utf-8') as fh:
                    json.dump(metrics, fh)
                kwargs['metrics'] = metrics_path
            call_command('register_model_version', **kwargs)

    # ── 唯一性 ──────────────────────────────────────────────────────────
    def test_only_one_active_version(self):
        self._register('v1', classes={'0': 'a'}, activate=True)
        self._register('v2', classes={'0': 'a'}, activate=True)
        self.assertEqual(ModelVersion.objects.filter(is_active=True).count(), 1)
        self.assertEqual(ModelVersion.active().name, 'v2')

    # ── 更新语义 ────────────────────────────────────────────────────────
    def test_same_name_updates_metrics(self):
        self._register('v1', classes={'0': 'a'}, metrics={'mAP50': 0.9})
        self._register('v1', classes={'0': 'a'}, metrics={'mAP50': 0.93})
        self.assertEqual(ModelVersion.objects.count(), 1)
        self.assertAlmostEqual(ModelVersion.objects.get().metrics['mAP50'], 0.93)

    # ── 类别指纹 ────────────────────────────────────────────────────────
    def test_classes_fingerprint_is_stable(self):
        self._register('v1', classes={'0': 'a', '1': 'b'})
        first = ModelVersion.objects.get(name='v1').classes_sha256
        # 同样的映射（顺序不同）指纹必须一样
        self._register('v2', classes={'1': 'b', '0': 'a'})
        second = ModelVersion.objects.get(name='v2').classes_sha256
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)

    def test_activation_refused_when_classes_changed(self):
        self._register('v1', classes={'0': 'a'}, activate=True)
        with self.assertRaises(Exception) as ctx:
            self._register('v2', classes={'0': 'b'}, activate=True)
        self.assertIn('标签映射与当前线上版本不同', str(ctx.exception))
        # 拒绝之后线上版本仍是 v1
        self.assertEqual(ModelVersion.active().name, 'v1')

    def test_force_allows_class_change(self):
        self._register('v1', classes={'0': 'a'}, activate=True)
        self._register('v2', classes={'0': 'b'}, activate=True, force=True)
        self.assertEqual(ModelVersion.active().name, 'v2')

    # ── 与识别记录的关联 ────────────────────────────────────────────────
    def test_detection_records_carry_active_version(self):
        User = get_user_model()
        user = User.objects.create_user(
            username='zz_mv_user', password='pw12345678', role='USER',
            email='zz_mv_user@example.invalid')
        token = Token.objects.create(user=user)
        pest = PestInfo.objects.create(
            name='苹果黑星病', name_en='Apple scab', crop_type='苹果', crop_type_en='Apple',
            english_identifier='apple_scab_zzmv', symptoms='x')

        self._register('v1', classes={'0': 'a'}, activate=True)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = client.post(
            '/api/ros/detection/',
            {'disease_identifier': 'apple_scab_zzmv', 'confidence': 0.9},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.content)

        history = DetectionHistory.objects.get(pk=response.data['id'])
        self.assertIsNotNone(history.model_version)
        self.assertEqual(history.model_version.name, 'v1')

        # 换版本后，老记录仍是 v1
        self._register('v2', classes={'0': 'a'}, activate=True)
        history.refresh_from_db()
        self.assertEqual(history.model_version.name, 'v1')

        DetectionHistory.objects.filter(pk=history.pk).delete()
        pest.delete()
        user.delete()

    def test_api_exposes_model_version_name(self):
        """531 批：识别记录接口要把版本名带出来（否则界面显示不了）"""
        from django.contrib.auth import get_user_model as gum
        from rest_framework.authtoken.models import Token as Tok
        from rest_framework.test import APIClient as Client

        user = gum().objects.create_user(
            username='zz_mv_api', password='pw12345678', role='USER',
            email='zz_mv_api@example.invalid')
        token = Tok.objects.create(user=user)
        self._register('v9.9-test', classes={'0': 'a'}, activate=True)

        from .models import DetectionHistory
        record = DetectionHistory.objects.create(
            user=user, detection_result='测试', confidence=0.5,
            model_version=ModelVersion.active())

        client = Client()
        client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = client.get('/api/detection-history/')
        self.assertEqual(response.status_code, 200, response.content)

        # 该接口的实际结构是 {'code':200,'msg':'success','data':{'items':[...]}}；
        # 用例尽量兼容几种常见包装，避免以后改结构就红
        data = response.data
        items = data
        while isinstance(items, dict):
            for key in ('results', 'items', 'data'):
                if isinstance(items.get(key), (list, dict)):
                    items = items[key]
                    break
            else:
                items = []
                break
        rows = [row for row in items if isinstance(row, dict)]
        self.assertTrue(rows, f'响应结构异常：{type(data)} {str(data)[:200]}')

        target = next(row for row in rows if row['id'] == record.id)
        self.assertEqual(target['model_version_name'], 'v9.9-test')

        record.delete()
        user.delete()

    # ── 公开接口 ────────────────────────────────────────────────────────
    def test_public_endpoint_reports_active_version(self):
        self._register('v1.3', classes={'0': 'a', '1': 'b'},
                       metrics={'mAP50': 0.915, 'P': 0.878}, activate=True)
        response = APIClient().get('/api/model-version/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['registered'])
        self.assertEqual(response.data['version']['name'], 'v1.3')
        self.assertEqual(response.data['version']['class_count'], 2)
        self.assertAlmostEqual(response.data['version']['metrics']['mAP50'], 0.915)

    def test_public_endpoint_without_registration(self):
        response = APIClient().get('/api/model-version/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['registered'])
        self.assertIsNone(response.data['version'])


class AdminModelVersionApiTests(TestCase):
    """管理端模型版本接口（第 532 批）

    · 非管理员一律 403（换模型影响全站识别结果）
    · 列表返回全部版本、标出 active
    · 切换会把其它版本取消激活，并写一条管理审计日志
    """

    def setUp(self):
        from django.contrib.auth import get_user_model
        from .models_audit import AdminAuditLog

        self.audit_model = AdminAuditLog
        ModelVersion.objects.all().delete()

        User = get_user_model()
        self.admin = User.objects.create_user(
            username='zz_mvadmin', password='pw12345678', role='ADMIN',
            email='zz_mvadmin@example.invalid', is_staff=True)
        self.normal = User.objects.create_user(
            username='zz_mvnormal', password='pw12345678', role='USER',
            email='zz_mvnormal@example.invalid')

        self.v1 = ModelVersion.objects.create(name='v1-admin', classes={'0': 'a'}, is_active=True)
        self.v2 = ModelVersion.objects.create(name='v2-admin', classes={'0': 'a'},
                                              metrics={'mAP50': 0.93})

    def tearDown(self):
        ModelVersion.objects.all().delete()
        from django.contrib.auth import get_user_model
        get_user_model().objects.filter(username__startswith='zz_mv').delete()

    def test_requires_admin(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.normal)
        self.assertEqual(client.get('/api/admin/model-versions/').status_code, 403)
        self.assertEqual(
            client.post(f'/api/admin/model-versions/{self.v2.id}/activate/').status_code, 403)

    def test_list_returns_versions_and_active(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.admin)
        response = client.get('/api/admin/model-versions/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)
        self.assertEqual(response.data['active']['name'], 'v1-admin')
        names = [row['name'] for row in response.data['results']]
        self.assertIn('v2-admin', names)

    def test_activate_switches_and_logs(self):
        from rest_framework.test import APIClient
        before = self.audit_model.objects.count()
        client = APIClient()
        client.force_authenticate(user=self.admin)
        response = client.post(f'/api/admin/model-versions/{self.v2.id}/activate/')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data['previous'], 'v1-admin')

        self.v1.refresh_from_db()
        self.v2.refresh_from_db()
        self.assertFalse(self.v1.is_active)
        self.assertTrue(self.v2.is_active)
        self.assertEqual(ModelVersion.active().name, 'v2-admin')
        self.assertEqual(self.audit_model.objects.count(), before + 1)

    def test_activate_missing_returns_404(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user=self.admin)
        self.assertEqual(
            client.post('/api/admin/model-versions/999999/activate/').status_code, 404)
