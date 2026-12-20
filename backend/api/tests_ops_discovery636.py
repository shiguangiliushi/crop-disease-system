"""第 636 批：从"能查"到"真的被用"的三件 —— 入口来源、动态待办、清旧账。

覆盖：
  · `list_feedback(sort='oldest', min_age_days=N)`：最久优先、超过 N 天、age_days、
    oldest_age_days、证据/摘要带积压天数；`_plan` 从"最久没处理的 5 条反馈"读 sort/limit；
  · `GET …/ops/stats/`：`suggestions` 按当前待处理反馈动态生成（含最旧/超过 30 天）；
    `by_source` 分布；`source` 白名单落库（未知值归空，不影响问答）；
  · `GET /api/feedback/?ordering=timestamp`：管理端清旧账的最旧优先（只认白名单值）；
  · "备份昨晚成功了吗？失败原因…" → health + howto（先看当前状态再给步骤）。
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from .assistant.ops import intent, orchestrator, prompts, tools
from .models import Feedback
from .models_assistant_ops import OpsAssistantTurn

User = get_user_model()
ASK_URL = '/api/admin/assistant/ops/ask/'
STATS_URL = '/api/admin/assistant/ops/stats/'


def make_admin(username: str):
    return User.objects.create_user(
        username=username, password='pw12345678', role='ADMIN',
        is_staff=True, is_superuser=True)


def make_feedback(status='pending', category='suggestion', age_days=0):
    item = Feedback.objects.create(category=category, status=status)
    if age_days:
        Feedback.objects.filter(pk=item.pk).update(
            timestamp=timezone.now() - timedelta(days=age_days))
    item.refresh_from_db()
    return item


class OpsAgingPlan636Tests(SimpleTestCase):
    def test_oldest_question_routes_to_feedback_and_plan(self):
        question = '最久没处理的 5 条反馈'
        self.assertIn('feedback', intent.detect(question))
        plan = dict(orchestrator._plan(['feedback'], question))
        self.assertEqual(plan['list_feedback'].get('sort'), 'oldest')
        self.assertEqual(plan['list_feedback'].get('limit'), 5)
        self.assertNotIn('min_age_days', plan['list_feedback'])

    def test_over_n_days_reads_min_age(self):
        plan = dict(orchestrator._plan(['feedback'], '超过 30 天未处理的反馈有多少条'))
        self.assertEqual(plan['list_feedback'].get('min_age_days'), 30)
        self.assertEqual(plan['list_feedback'].get('sort'), 'oldest')
        week = dict(orchestrator._plan(['feedback'], '超过一周没处理的反馈有哪些'))
        self.assertEqual(week['list_feedback'].get('min_age_days'), 7)

    def test_oldest_n_limit_from_phrase(self):
        plan = dict(orchestrator._plan(['feedback'], '最旧 10 条待处理反馈'))
        self.assertEqual(plan['list_feedback'].get('sort'), 'oldest')
        self.assertEqual(plan['list_feedback'].get('limit'), 10)

    def test_backup_success_question_checks_health_plus_howto(self):
        question = '备份昨晚成功了吗？失败原因和修复步骤'
        intents = intent.detect(question)
        self.assertIn('health', intents)
        self.assertIn('howto', intents)
        names = {name for name, _args in orchestrator._plan(intents, question)}
        self.assertIn('get_system_health', names)
        self.assertIn('search_ops_docs', names)


class OpsAgingTool636Tests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.oldest = make_feedback(age_days=120)
        self.old = make_feedback(category='bug', age_days=40)
        self.new = make_feedback(age_days=2)
        self.resolved = make_feedback(status='resolved', age_days=1)

    def test_oldest_first_and_age_fields(self):
        result = tools.list_feedback('pending', 10, 'oldest', 0)
        self.assertTrue(result.ok, result.error)
        data = result.data
        self.assertEqual(data['sort'], 'oldest')
        self.assertEqual(data['min_age_days'], 0)
        self.assertEqual([row['id'] for row in data['items']],
                         [self.oldest.id, self.old.id, self.new.id])
        self.assertEqual(data['total'], 3)
        self.assertEqual(data['oldest_age_days'], 120)
        ages = {row['id']: row['age_days'] for row in data['items']}
        self.assertEqual(ages[self.oldest.id], 120)
        self.assertEqual(ages[self.old.id], 40)
        self.assertEqual(ages[self.new.id], 2)
        self.assertIn('积压 120 天', result.evidence[0]['lines'][0])
        self.assertIn('最旧', result.evidence[0]['title'])
        self.assertIn('最旧已 120 天', result.evidence[0]['title'])

    def test_min_age_days_filters_and_keeps_oldest_order(self):
        data = tools.list_feedback('pending', 10, 'oldest', 30).data
        self.assertEqual([row['id'] for row in data['items']], [self.oldest.id, self.old.id])
        self.assertEqual(data['total'], 2)
        self.assertEqual(data['min_age_days'], 30)
        self.assertEqual(data['oldest_age_days'], 120)
        self.assertTrue(all(row['age_days'] >= 30 for row in data['items']))

    def test_min_age_limit_and_remaining(self):
        data = tools.list_feedback('pending', 1, 'oldest', 30).data
        self.assertEqual([row['id'] for row in data['items']], [self.oldest.id])
        self.assertEqual(data['returned'], 1)
        self.assertEqual(data['remaining'], 1)
        evidence = tools.list_feedback('pending', 1, 'oldest', 30).evidence[0]
        self.assertIn('超过 30 天未处理', evidence['title'])

    def test_default_newest_order_unchanged(self):
        data = tools.list_feedback('pending', 10).data
        self.assertEqual(data['sort'], 'newest')
        self.assertEqual([row['id'] for row in data['items']],
                         [self.new.id, self.old.id, self.oldest.id])

    def test_empty_when_nothing_older_than_n(self):
        data = tools.list_feedback('pending', 10, 'oldest', 500).data
        self.assertEqual(data['total'], 0)
        self.assertEqual(data['items'], [])
        self.assertIsNone(data['oldest_age_days'])

    def test_summary_mentions_oldest_and_age(self):
        result = tools.list_feedback('pending', 5, 'oldest', 30)
        answer = prompts.deterministic_answer([result], reason='llm_disabled')
        self.assertIn('超过 30 天未处理', answer)
        self.assertIn('最旧一条已积压 120 天', answer)
        self.assertIn(f'#{self.oldest.id}', answer)
        self.assertIn('积压 120 天', answer)


class OpsSourceAndSuggestions636Tests(APITestCase):
    def setUp(self):
        self.admin = make_admin('zz_ops636_admin')
        self.client.force_authenticate(self.admin)

    def _ask(self, question, **extra):
        resp = self.client.post(ASK_URL, {'question': question, **extra}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return resp.json()

    def test_source_whitelist_persisted(self):
        self._ask('现在有多少个用户', source='global_entry')
        self.assertEqual(OpsAssistantTurn.objects.latest('id').source, 'global_entry')
        self._ask('系统健康现在什么状态？', source='EVIL; drop table')
        self.assertEqual(OpsAssistantTurn.objects.latest('id').source, '')
        self._ask('这周谁删了帖子？')
        self.assertEqual(OpsAssistantTurn.objects.latest('id').source, '')

    def test_stats_by_source_distribution(self):
        self._ask('现在有多少个用户', source='global_entry')
        self._ask('系统健康现在什么状态？', source='global_entry')
        self._ask('这周谁删了帖子？', source='suggestion')
        data = self.client.get(STATS_URL, {'days': 7}).json()
        by_source = {row['source']: row['count'] for row in data['by_source']}
        self.assertEqual(by_source, {'global_entry': 2, 'suggestion': 1})
        self.assertEqual(data['suggestions'][-3:][0]['key'], 'health')

    def test_dynamic_suggestions_zh_old_feedback(self):
        make_feedback(age_days=60)
        make_feedback(age_days=5)
        make_feedback(status='resolved', age_days=3)
        data = self.client.get(STATS_URL, {'days': 7, 'lang': 'zh'}).json()
        keys = [row['key'] for row in data['suggestions']]
        self.assertEqual(keys[:2], ['oldest_pending', 'stale_30d'])
        self.assertIn('health', keys)
        oldest = data['suggestions'][0]
        self.assertEqual(oldest['label'], '最久未处理的 2 条反馈')
        self.assertEqual(oldest['question'], '最久未处理的 2 条反馈')
        self.assertIn('超过 30 天', data['suggestions'][1]['question'])

    def test_dynamic_suggestions_en_and_no_pending(self):
        Feedback.objects.all().delete()
        data = self.client.get(STATS_URL, {'days': 7, 'lang': 'en'}).json()
        keys = [row['key'] for row in data['suggestions']]
        self.assertEqual(keys, ['health', 'backup', 'audit'])
        self.assertEqual(data['suggestions'][0]['label'], 'What is the current system health?')

    def test_oldest_feedback_question_answers_ids_and_link(self):
        oldest = make_feedback(age_days=120)
        newer = make_feedback(age_days=5)
        body = self._ask('最久没处理的 2 条反馈', source='suggestion')
        self.assertEqual(body['intent'], 'feedback')
        self.assertEqual([item['name'] for item in body['tools']],
                         ['get_feedback_overview', 'list_feedback'])
        answer = body['answer']
        self.assertIn(f'#{oldest.id}', answer)
        self.assertIn(f'#{newer.id}', answer)
        self.assertLess(answer.index(f'#{oldest.id}'), answer.index(f'#{newer.id}'))
        self.assertIn('积压 120 天', answer)
        self.assertIn('最旧', answer)
        self.assertEqual(body['links'][0]['key'], 'feedback_oldest')
        self.assertEqual(body['links'][0]['to'], '/admin/feedback?status=pending&ordering=timestamp')
        self.assertEqual(body['links'][0]['label'], '查看最久未处理的反馈')
        self.assertEqual(OpsAssistantTurn.objects.latest('id').source, 'suggestion')


class FeedbackOrdering636Tests(APITestCase):
    def setUp(self):
        self.admin = make_admin('zz_ops636_order')
        self.client.force_authenticate(self.admin)
        self.oldest = make_feedback(age_days=100)
        self.mid = make_feedback(age_days=10)
        self.new = make_feedback(age_days=1)

    def _ids(self, **params):
        resp = self.client.get('/api/feedback/', {'status': 'pending', 'page_size': 50, **params})
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return [row['id'] for row in resp.json()['results']]

    def test_default_newest_first(self):
        self.assertEqual(self._ids()[:3], [self.new.id, self.mid.id, self.oldest.id])

    def test_ordering_timestamp_is_oldest_first(self):
        self.assertEqual(self._ids(ordering='timestamp')[:3],
                         [self.oldest.id, self.mid.id, self.new.id])

    def test_unknown_ordering_falls_back_to_newest(self):
        self.assertEqual(self._ids(ordering='-id; DROP TABLE')[0], self.new.id)
