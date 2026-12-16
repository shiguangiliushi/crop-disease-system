"""系统助手可逆写的**撤销**（第 477 批）。

## 为什么值得单独测

撤销是"补偿操作"，它的失败方式都很安静：

  · 凭据落库失败 → 按钮不出现，用户以为"这个操作不能撤销"；
  · 快照抓晚了（写入之后才抓）→ 撤销会把字段写成"改后的值"，等于没撤；
  · 凭据能重复消费 → 第二次点会把中间的人工改动冲掉；
  · 别人的凭据也能点 → 两个管理员互相撤销对方的判断。

下面每一条都对应上面一种失败方式。
"""
import time
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .assistant.ops import actions, undo as undo_mod
from .models import Feedback, PestInfo
from .models_assistant_ops import OpsActionUndo

User = get_user_model()


def _execute(name, args, user):
    validated, error = actions.validate(name, args)
    assert validated is not None, error
    return actions.execute(validated, user=user)


class OpsUndoTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='undo_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.other = User.objects.create_user(
            username='undo_other', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.pest = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
        )
        self.feedback = Feedback.objects.create(
            user=self.admin, category='recognition', is_correct=False,
            status='pending', verify_status='pending', disease_name='番茄早疫病',
            confidence=0.4,
        )
        self.client_admin = APIClient()
        self.client_admin.force_authenticate(user=self.admin)

    # ── 凭据本身 ────────────────────────────────────────────────────────

    def test_mark_handled_leaves_undo_credential(self):
        result = _execute('mark_feedback_handled',
                          {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)
        self.assertTrue(result.ok)
        self.assertIn('undo', result.data)

        entry = OpsActionUndo.objects.get(pk=result.data['undo']['id'])
        #: 快照必须是**改之前**的值，否则撤销等于没撤
        self.assertEqual(entry.before_state['status'], 'pending')

    @override_settings(OPS_IRREVERSIBLE_ENABLED=True)
    def test_delete_feedback_has_no_undo(self):
        """删除是不可逆的，不该发撤销凭据（它走二次确认那条路）。"""
        validated, error = actions.validate('delete_feedback', {'feedback_id': self.feedback.id})
        self.assertIsNotNone(validated, error)
        result = actions.execute(validated, user=self.admin, confirmed=True)
        self.assertTrue(result.ok)
        self.assertNotIn('undo', result.data)
        self.assertFalse(OpsActionUndo.objects.exists())

    # ── 撤销效果 ────────────────────────────────────────────────────────

    def test_undo_restores_previous_state(self):
        _execute('mark_feedback_handled',
                 {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)
        entry = OpsActionUndo.objects.first()

        ok, message = undo_mod.undo(entry, user=self.admin)
        self.assertTrue(ok, message)

        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.status, 'pending')
        self.assertIsNone(self.feedback.handled_at)

    def test_undo_restores_reply_text(self):
        self.feedback.admin_reply = '原来的回复'
        self.feedback.save(update_fields=['admin_reply'])

        _execute('reply_feedback',
                 {'feedback_id': self.feedback.id, 'reply': '新回复', 'status': 'resolved'},
                 self.admin)
        entry = OpsActionUndo.objects.first()

        ok, _ = undo_mod.undo(entry, user=self.admin)
        self.assertTrue(ok)
        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.admin_reply, '原来的回复', '必须还原原文，不是清空')

    def test_second_undo_is_refused(self):
        _execute('mark_feedback_handled',
                 {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)
        entry = OpsActionUndo.objects.first()
        self.assertTrue(undo_mod.undo(entry, user=self.admin)[0])

        #: 中间有人手工改过，第二次撤销不能把它冲掉
        self.feedback.refresh_from_db()
        self.feedback.status = 'ignored'
        self.feedback.save(update_fields=['status'])

        entry.refresh_from_db()
        ok, message = undo_mod.undo(entry, user=self.admin)
        self.assertFalse(ok)
        self.assertIn('已经撤销过', message)
        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.status, 'ignored')

    def test_expired_credential_is_refused(self):
        _execute('mark_feedback_handled',
                 {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)
        entry = OpsActionUndo.objects.first()
        entry.expires_at = timezone.now() - timedelta(seconds=1)
        entry.save(update_fields=['expires_at'])

        ok, message = undo_mod.undo(entry, user=self.admin)
        self.assertFalse(ok)
        self.assertIn('窗口已过', message)

    # ── 接口层 ──────────────────────────────────────────────────────────

    def test_endpoint_undoes_for_owner(self):
        _execute('mark_feedback_handled',
                 {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)
        entry = OpsActionUndo.objects.first()

        resp = self.client_admin.post(f'/api/admin/assistant/ops/undo/{entry.pk}/')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['ok'])

    def test_endpoint_refuses_other_admin(self):
        _execute('mark_feedback_handled',
                 {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)
        entry = OpsActionUndo.objects.first()

        client = APIClient()
        client.force_authenticate(user=self.other)
        resp = client.post(f'/api/admin/assistant/ops/undo/{entry.pk}/')
        self.assertEqual(resp.status_code, 403)
        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.status, 'resolved', '别人不能撤销')

    def test_list_only_shows_own_and_live(self):
        _execute('mark_feedback_handled',
                 {'feedback_id': self.feedback.id, 'status': 'resolved'}, self.admin)

        resp = self.client_admin.get('/api/admin/assistant/ops/undo/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data['rows']), 1)
        self.assertGreater(resp.data['rows'][0]['seconds_left'], 0)

        client = APIClient()
        client.force_authenticate(user=self.other)
        self.assertEqual(len(client.get('/api/admin/assistant/ops/undo/').data['rows']), 0)
