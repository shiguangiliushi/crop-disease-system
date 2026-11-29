"""助手问答明细（第 458 批）的接口测试。

## 为什么要有这两个接口

外部实测说"对话记录、工具调用明细没看到" —— 数据一直在 `OpsAssistantTurn`，
但管理端只给聚合数字（周趋势、降级率），没有单轮下钻。所以缺的是**展示**，不是存储。

## 口径要点

- `tool_calls` 里只有 `name/ok/ms/error`，**没有返回值**（刻意：返回值含部署细节）；
- 列表给摘要（问题 / 意图 / 工具名 / 是否降级），详情才给全量 `tool_calls`；
- `?failed=1` 只看"有工具报错"的轮次 —— 排查时最常用；
- 只有全权管理员能看（与操作日志同档）。
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient, APITestCase

from .models_assistant_ops import OpsAssistantTurn

User = get_user_model()

LIST_URL = '/api/admin/assistant/turns/'


class AssistantTurnAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='turn_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        self.plain = User.objects.create_user(username='turn_plain', password='pw123456')

        self.ok_turn = OpsAssistantTurn.objects.create(
            user=self.admin, question='系统健康什么状态', answer='整体 ok，32 项检查。',
            intent='health', latency_ms=22, model='deepseek-chat',
            tool_calls=[{'name': 'get_system_health', 'ok': True, 'ms': 22, 'error': ''}],
            usage={'prompt_tokens': 100, 'completion_tokens': 20},
        )
        self.degraded_turn = OpsAssistantTurn.objects.create(
            user=self.admin, question='把反馈 #999 标为已处理', answer='没有执行：反馈不存在',
            intent='', degraded=True, degrade_reason='action_failed', latency_ms=1,
            tool_calls=[{'name': 'mark_feedback_handled', 'ok': False, 'ms': 1, 'error': 'not found'}],
        )

        self.client_admin = APIClient()
        self.client_admin.force_authenticate(user=self.admin)
        self.client_plain = APIClient()
        self.client_plain.force_authenticate(user=self.plain)

    def test_requires_full_admin(self):
        self.assertEqual(self.client_plain.get(LIST_URL).status_code, 403)
        self.assertEqual(
            self.client_plain.get(f'{LIST_URL}{self.ok_turn.id}/').status_code, 403,
        )

    def test_list_is_summary_only(self):
        data = self.client_admin.get(LIST_URL).data
        self.assertEqual(data['count'], 2)
        row = next(item for item in data['results'] if item['id'] == self.ok_turn.id)
        self.assertEqual(row['tool_names'], ['get_system_health'])
        self.assertEqual(row['tool_count'], 1)
        self.assertIn('系统健康', row['question'])
        #: 列表不带全量 tool_calls / answer（避免一次拉太多）
        self.assertNotIn('tool_calls', row)
        self.assertNotIn('answer', row)

    def test_detail_returns_full_tool_calls(self):
        data = self.client_admin.get(f'{LIST_URL}{self.degraded_turn.id}/').data
        self.assertTrue(data['degraded'])
        self.assertEqual(data['degrade_reason'], 'action_failed')
        self.assertEqual(len(data['tool_calls']), 1)
        self.assertFalse(data['tool_calls'][0]['ok'])
        self.assertEqual(data['failed_tools'], ['mark_feedback_handled'])

    def test_degraded_filter(self):
        data = self.client_admin.get(LIST_URL, {'degraded': 1}).data
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0]['id'], self.degraded_turn.id)

    def test_failed_tool_filter(self):
        data = self.client_admin.get(LIST_URL, {'failed': 1}).data
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0]['id'], self.degraded_turn.id)

    def test_missing_turn_returns_404(self):
        resp = self.client_admin.get(f'{LIST_URL}999999/')
        self.assertEqual(resp.status_code, 404)
        self.assertIn('不存在', resp.data['detail'])

    def test_feedback_marks_verdict(self):
        """给一轮问答打"有用/没用"（第 460 批）。"""
        resp = self.client_admin.post(
            f'{LIST_URL}{self.ok_turn.id}/feedback/',
            {'verdict': 'useless', 'note': '结论太笼统'}, format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['verdict'], 'useless')

        detail = self.client_admin.get(f'{LIST_URL}{self.ok_turn.id}/').data
        self.assertEqual(detail['verdict'], 'useless')
        self.assertEqual(detail['feedback_note'], '结论太笼统')

    def test_feedback_rejects_bad_verdict(self):
        resp = self.client_admin.post(
            f'{LIST_URL}{self.ok_turn.id}/feedback/', {'verdict': 'meh'}, format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_feedback_requires_full_admin(self):
        resp = self.client_plain.post(
            f'{LIST_URL}{self.ok_turn.id}/feedback/', {'verdict': 'helpful'}, format='json',
        )
        self.assertEqual(resp.status_code, 403)


class OpsStatsVerdictTests(APITestCase):
    """运维质量看板的"有用 / 没用"聚合（第 470 批）。

    分母是**已评价**的条数：没评价的既不算有用也不算没用 ——
    拿全部问答当分母会把无用率稀释成没意义的小数。
    """

    def setUp(self):
        from django.contrib.auth import get_user_model

        from .models_assistant_ops import OpsAssistantTurn

        User = get_user_model()
        self.admin = User.objects.create_user(
            username='ov_admin', password='pw123456', is_staff=True, is_superuser=True,
        )
        for verdict in ('helpful', 'useless', 'useless', ''):
            OpsAssistantTurn.objects.create(
                user=self.admin, question='q', answer='a', verdict=verdict,
            )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_totals_include_verdict_counts(self):
        data = self.client.get('/api/admin/assistant/ops/stats/').data
        totals = data['totals']
        self.assertEqual(totals['helpful'], 1)
        self.assertEqual(totals['useless'], 2)
        self.assertEqual(totals['rated'], 3)
        self.assertAlmostEqual(totals['useless_rate'], round(2 / 3, 4))

    def test_no_ratings_gives_null_rate(self):
        from .models_assistant_ops import OpsAssistantTurn

        OpsAssistantTurn.objects.all().delete()
        OpsAssistantTurn.objects.create(user=self.admin, question='q', answer='a')
        data = self.client.get('/api/admin/assistant/ops/stats/').data
        self.assertIsNone(data['totals']['useless_rate'])


class OpsTurnIdContractTests(TestCase):
    """`_respond()` 必须把本轮行 id 带回响应（第 472 批）。

    前端靠 `turn_id` 决定要不要显示"有用/没用"。漏了这个字段不会报错，
    只会让按钮**静默消失** —— 所以两端各钉一个 spec/测试。
    """

    def test_respond_and_done_carry_turn_id(self):
        import time

        from django.contrib.auth import get_user_model

        from .assistant.ops import orchestrator

        user = get_user_model().objects.create_user(
            username='tid_admin', password='pw123456',
        )
        payload = orchestrator._respond(
            user=user, question='q', answer='a', intents=['health'],
            results=[], degraded=False, reason='', verified=True,
            started=time.time(),
        )
        self.assertIsNotNone(payload['turn_id'])
        self.assertEqual(orchestrator._done(payload)['turn_id'], payload['turn_id'])

    def test_respond_without_persist_has_null_turn_id(self):
        import time

        from django.contrib.auth import get_user_model

        from .assistant.ops import orchestrator

        user = get_user_model().objects.create_user(
            username='tid_admin2', password='pw123456',
        )
        payload = orchestrator._respond(
            user=user, question='q', answer='a', intents=['health'],
            results=[], degraded=False, reason='', verified=True,
            started=time.time(), persist=False,
        )
        self.assertIsNone(payload['turn_id'])
