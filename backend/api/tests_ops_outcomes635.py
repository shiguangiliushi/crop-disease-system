"""第 635 批：结果指标（"任务是否办完"）与下一步点击观测。

覆盖：
  · `POST /api/admin/assistant/ops/links/click/`：仅全权管理员、只能记自己的问答、仅站内链接、
    同一 (turn,key) 重复点只记一次；
  · `GET  /api/admin/assistant/ops/stats/` 的 `outcomes`：可逆写成功/撤销率、待确认写结果、
    下一步点击（按问答去重）/点击率、重复提问率；
  · 分母口径：点击率 = 点过下一步的问答数 / 窗口内问答数；重复提问只按"同一管理员 + 同一原话"。
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from .models_assistant_ops import (
    OpsActionUndo,
    OpsAssistantLinkClick,
    OpsAssistantTurn,
    OpsPendingWrite,
)

User = get_user_model()
CLICK_URL = '/api/admin/assistant/ops/links/click/'
STATS_URL = '/api/admin/assistant/ops/stats/'


def make_admin(username: str):
    return User.objects.create_user(
        username=username, password='pw12345678', role='ADMIN',
        is_staff=True, is_superuser=True)


def make_turn(user, question='待处理的反馈有多少条？', intent='feedback', **extra):
    return OpsAssistantTurn.objects.create(
        user=user, question=question, answer='答', intent=intent, **extra)


class OpsLinkClickApi635Tests(APITestCase):
    def setUp(self):
        self.admin = make_admin('zz_ops635_admin')
        self.other_admin = make_admin('zz_ops635_other')
        self.turn = make_turn(self.admin)
        self.other_turn = make_turn(self.other_admin)
        self.client.force_authenticate(self.admin)

    def _post(self, **payload):
        return self.client.post(CLICK_URL, payload, format='json')

    def test_records_own_turn_and_dedupes_same_key(self):
        url = '/admin/feedback?status=pending'
        first = self._post(turn_id=self.turn.id, key='feedback_pending', to=url)
        self.assertEqual(first.status_code, 200, first.content[:300])
        self.assertEqual(first.json(), {
            'ok': True, 'recorded': True, 'turn_id': self.turn.id, 'key': 'feedback_pending',
        })
        second = self._post(turn_id=self.turn.id, key='feedback_pending', to=url)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.json()['recorded'], '同一问答同一按钮重复点不重复计数')
        self.assertEqual(OpsAssistantLinkClick.objects.filter(turn=self.turn).count(), 1)
        click = OpsAssistantLinkClick.objects.get(turn=self.turn)
        self.assertEqual(click.user_id, self.admin.id)
        self.assertEqual(click.to, url)

    def test_different_key_on_same_turn_is_another_click_but_one_clicked_turn(self):
        self.assertTrue(self._post(turn_id=self.turn.id, key='feedback_pending',
                                   to='/admin/feedback?status=pending').json()['recorded'])
        self.assertTrue(self._post(turn_id=self.turn.id, key='feedback',
                                   to='/admin/feedback').json()['recorded'])
        self.assertEqual(OpsAssistantLinkClick.objects.filter(turn=self.turn).count(), 2)

    def test_rejects_link_outside_admin_path(self):
        for to in ('https://evil.example/x', '//evil.example/x', '/media/a.png', '/admin/../x', ''):
            with self.subTest(to=to):
                resp = self._post(turn_id=self.turn.id, key='k', to=to)
                self.assertEqual(resp.status_code, 400)
        self.assertEqual(OpsAssistantLinkClick.objects.count(), 0)

    def test_rejects_missing_or_invalid_turn_id(self):
        for turn_id in (None, '', 'abc', 999999):
            with self.subTest(turn_id=turn_id):
                resp = self._post(turn_id=turn_id, key='k', to='/admin/users')
                self.assertIn(resp.status_code, (400, 404))
        self.assertEqual(OpsAssistantLinkClick.objects.count(), 0)

    def test_cannot_record_click_on_another_admins_turn(self):
        resp = self._post(turn_id=self.other_turn.id, key='k', to='/admin/users')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(OpsAssistantLinkClick.objects.count(), 0)

    def test_non_admin_is_forbidden(self):
        normal = User.objects.create_user(username='zz_ops635_user', password='pw12345678')
        self.client.force_authenticate(normal)
        resp = self._post(turn_id=self.turn.id, key='k', to='/admin/users')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(OpsAssistantLinkClick.objects.count(), 0)


class OpsOutcomeStats635Tests(APITestCase):
    def setUp(self):
        self.admin = make_admin('zz_ops635_stats')
        self.other = User.objects.create_user(username='zz_ops635_other_user', password='pw12345678')
        self.now = timezone.now()

        # 4 条管理员的问答（其中 t1/t2 重复同一问题）+ 1 条别人的同样问题（不算重复）
        self.t1 = make_turn(self.admin, '待处理的反馈有多少条？', 'feedback', latency_ms=800)
        self.t2 = make_turn(self.admin, '待处理的反馈有多少条？', 'feedback', latency_ms=700)
        self.t3 = make_turn(self.admin, '帮我把 test 用户停用', 'capability', latency_ms=2)
        self.t4 = make_turn(self.admin, '把反馈 #1 标为已处理', 'action', latency_ms=20)
        self.t_other = make_turn(self.other, '待处理的反馈有多少条？', 'feedback')

    def _seed_outcomes(self):
        """两条可逆写（一条被撤销）+ 三条待确认写（确认/取消/过期各一 → 确认率 1/3）。"""
        OpsActionUndo.objects.create(
            user=self.admin, action='mark_feedback_handled', target_type='feedback',
            target_id=1, target_repr='反馈 #1', expires_at=self.now + timedelta(minutes=5),
            consumed_at=self.now, undone_by=self.admin)
        OpsActionUndo.objects.create(
            user=self.admin, action='reply_feedback', target_type='feedback',
            target_id=1, target_repr='反馈 #1', expires_at=self.now + timedelta(minutes=10))
        for token, status_value in (('t-confirmed', 'confirmed'), ('t-cancelled', 'cancelled'),
                                    ('t-expired', 'expired')):
            OpsPendingWrite.objects.create(
                token=token, action='delete_feedback', args={'feedback_id': 1},
                target='反馈 #1', status=status_value, user=self.admin,
                question='删除反馈 #1', expires_at=self.now + timedelta(minutes=10))

    def _stats(self, **params):
        self.client.force_authenticate(self.admin)
        resp = self.client.get(STATS_URL, {'days': 30, **params})
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return resp.json()

    def _click(self, turn, key, to):
        self.client.force_authenticate(self.admin)
        resp = self.client.post(CLICK_URL, {'turn_id': turn.id, 'key': key, 'to': to}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content[:300])

    def test_empty_outcomes_have_nulls_not_fake_zero_rates(self):
        out = self._stats()['outcomes']
        self.assertEqual(out['actions_executed'], 0)
        self.assertEqual(out['actions_undone'], 0)
        self.assertIsNone(out['undo_rate'], '没有可逆写时撤销率是 null，不是 0%')
        # 有问答但没人点下一步 → 0.0；只有连问答都没有时才是 null
        self.assertEqual(out['link_clicks']['click_rate'], 0.0)
        self.assertEqual(out['link_clicks']['turns_clicked'], 0)
        self.assertEqual(out['pending_writes']['total'], 0)
        self.assertIsNone(out['pending_writes']['confirm_rate'])
        self.assertEqual(out['repeat_turns'], 1, 't1/t2 重复一次；别人的同样问题不算')
        self.assertEqual(out['repeat_rate'], 0.2)

    def test_outcomes_counts_and_rates(self):
        self._seed_outcomes()
        self._click(self.t1, 'feedback_pending', '/admin/feedback?status=pending')
        self._click(self.t3, 'users_search', '/admin/users?search=test')
        # 同一问答同一按钮重复点：不增加计数
        self._click(self.t1, 'feedback_pending', '/admin/feedback?status=pending')
        data = self._stats()
        out = data['outcomes']
        self.assertEqual(data['totals']['turns'], 5)
        self.assertEqual(out['actions_executed'], 2)
        self.assertEqual(out['actions_undone'], 1)
        self.assertEqual(out['undo_rate'], 0.5)
        self.assertEqual(out['pending_writes']['total'], 3)
        self.assertEqual(out['pending_writes']['confirmed'], 1)
        self.assertEqual(out['pending_writes']['cancelled'], 1)
        self.assertEqual(out['pending_writes']['expired'], 1)
        self.assertEqual(out['pending_writes']['decided'], 3)
        self.assertAlmostEqual(out['pending_writes']['confirm_rate'], 1 / 3, places=3)
        self.assertEqual(out['link_clicks']['total'], 2)
        self.assertEqual(out['link_clicks']['turns_clicked'], 2)
        self.assertEqual(out['link_clicks']['click_rate'], 0.4)
        self.assertEqual({row['key']: row['count'] for row in out['link_clicks']['by_key']},
                         {'feedback_pending': 1, 'users_search': 1})
        self.assertEqual(out['repeat_turns'], 1)
        self.assertEqual(out['repeat_rate'], 0.2)

    def test_outcomes_respect_the_time_window(self):
        self._seed_outcomes()
        # 10 天前：在 7 天窗口外、30 天窗口内
        old = self.now - timedelta(days=10)
        OpsAssistantTurn.objects.filter(pk__in=[self.t1.pk, self.t2.pk, self.t3.pk]).update(created_at=old)
        OpsActionUndo.objects.update(created_at=old)
        OpsPendingWrite.objects.update(created_at=old)
        click = OpsAssistantLinkClick.objects.create(
            turn=self.t4, user=self.admin, key='feedback', to='/admin/feedback')
        OpsAssistantLinkClick.objects.filter(pk=click.pk).update(created_at=old)
        # 窗口内只剩 t4 + t_other；点击/撤销/待确认都在窗口外
        out = self._stats(days=7)['outcomes']
        self.assertEqual(out['actions_executed'], 0)
        self.assertIsNone(out['undo_rate'])
        self.assertEqual(out['pending_writes']['total'], 0)
        self.assertEqual(out['link_clicks']['total'], 0)
        self.assertEqual(out['repeat_turns'], 0)
        self.assertEqual(self._stats(days=30)['outcomes']['actions_executed'], 2)

    def test_stats_requires_full_admin(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(STATS_URL).status_code, 403)
