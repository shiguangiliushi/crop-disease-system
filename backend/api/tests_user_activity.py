"""用户活动聚合接口测试（第 517 批）

回答用户的问题"后台管理能查明用户在干什么吗"：现在能 —— 一个弹窗里看到
该账号的登录/注册痕迹、识别记录、识别偏好与反馈。
这里钉住三条：门禁（USER_ADMIN）、统计口径（含 7 天/30 天）、私信不入场。
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from .models import DetectionHistory, Feedback, PestInfo
from .models_auth_event import AuthEvent


class AdminUserActivityTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='zz_act_admin', password='pw12345678', email='zz_act_admin@example.invalid',
            role='ADMIN')
        self.target = User.objects.create_user(
            username='zz_act_target', password='pw12345678', role='USER',
            email='zz_act_target@example.invalid')

        self.pest = PestInfo.objects.create(
            name='苹果黑星病', name_en='Apple scab', crop_type='苹果', crop_type_en='Apple',
            english_identifier='Apple___Apple_scab_zzact', symptoms='绒状霉层')

        # 识别：2 条（其中 1 条 10 天前）
        DetectionHistory.objects.create(
            user=self.target, detection_result='苹果黑星病', confidence=0.9,
            pest_info=self.pest, image='detection_uploads/zz_act_1.jpg')
        old = DetectionHistory.objects.create(
            user=self.target, detection_result='苹果黑星病', confidence=0.8,
            pest_info=self.pest, image='detection_uploads/zz_act_2.jpg')
        DetectionHistory.objects.filter(pk=old.pk).update(
            timestamp=timezone.now() - timedelta(days=10))

        # 认证事件：1 次失败 + 1 次锁定
        AuthEvent.objects.create(user=self.target, username='zz_act_target',
                                 event='login_fail', ip='203.0.113.5', detail='invalid_password')
        AuthEvent.objects.create(user=self.target, username='zz_act_target',
                                 event='login_locked', ip='203.0.113.5')

        # 反馈：1 条待处理
        Feedback.objects.create(user=self.target, category='suggestion',
                                suggestion='希望支持批量导出', status='pending')

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()
        Feedback.objects.filter(user__username__startswith='zz_act_').delete()
        AuthEvent.objects.filter(username__startswith='zz_act_').delete()
        DetectionHistory.objects.filter(user__username__startswith='zz_act_').delete()
        PestInfo.objects.filter(english_identifier='Apple___Apple_scab_zzact').delete()
        get_user_model().objects.filter(username__startswith='zz_act_').delete()

    def test_requires_user_admin(self):
        c_plain = APIClient(); c_plain.force_authenticate(user=self.target)
        self.assertEqual(
            c_plain.get(f'/api/admin/users/{self.target.id}/activity/').status_code,
            status.HTTP_403_FORBIDDEN)

    def test_returns_counts_and_timelines(self):
        c_admin = APIClient(); c_admin.force_authenticate(user=self.admin)
        response = c_admin.get(f'/api/admin/users/{self.target.id}/activity/')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)

        data = response.data
        self.assertEqual(data['user']['username'], 'zz_act_target')
        counts = data['counts']
        self.assertEqual(counts['detections_total'], 2)
        self.assertEqual(counts['detections_7d'], 1, '10 天前那条不算 7 天内')
        self.assertEqual(counts['login_fail_7d'], 1)
        self.assertEqual(counts['login_locked_total'], 1)
        self.assertEqual(counts['feedback_pending'], 1)

        self.assertEqual(len(data['recent_detections']), 2)
        self.assertEqual(len(data['recent_auth_events']), 2)
        self.assertEqual(len(data['recent_feedback']), 1)
        self.assertEqual(data['top_pests'][0]['name'], '苹果黑星病')
        self.assertEqual(data['top_pests'][0]['count'], 2)

    def test_export_csv_contains_activity(self):
        """导出 CSV：带 BOM、含三类行（认证/识别/反馈），且写一条管理审计日志。"""
        from .models_audit import AdminAuditLog

        before = AdminAuditLog.objects.count()
        c_admin = APIClient(); c_admin.force_authenticate(user=self.admin)
        response = c_admin.get(f'/api/admin/users/{self.target.id}/activity/export/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('attachment; filename="user-zz_act_target-activity-',
                      response['Content-Disposition'])

        text = response.content.decode('utf-8-sig')
        self.assertTrue(text.startswith('类型,时间,内容'), text[:40])
        self.assertIn('认证', text)
        self.assertIn('识别', text)
        self.assertIn('反馈', text)
        self.assertIn('苹果黑星病', text)
        self.assertEqual(AdminAuditLog.objects.count(), before + 1)

    def test_export_requires_user_admin(self):
        c_plain = APIClient(); c_plain.force_authenticate(user=self.target)
        self.assertEqual(
            c_plain.get(f'/api/admin/users/{self.target.id}/activity/export/').status_code,
            status.HTTP_403_FORBIDDEN)

    def test_no_private_messages_in_payload(self):
        """私信内容不进管理端（隐私边界）"""
        c_admin = APIClient(); c_admin.force_authenticate(user=self.admin)
        body = c_admin.get(f'/api/admin/users/{self.target.id}/activity/').content.decode()
        self.assertNotIn('message', body.lower())
        self.assertNotIn('私信内容', body)
