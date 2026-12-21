"""第 634 批：从"能查数"往"能办事"走的一小步 —— 反馈列表闭环、下一步链接、短句同义。

对应后台管理人员真实路径：
  1. "待处理反馈有多少条" 之后直接问 "是哪几条" → `list_feedback` 只回编号/类型/时间，
     可按编号走已有可逆写（标记已处理/回复）→ 撤销/审计；
  2. "帮我把 test 用户停用 / 把帖子删了" → 不只拒绝：给对应管理页深链（带搜索词）；
  3. 线上真实失败过的短句 "看数据 / 运行数据" → `stats`，不再 no_intent。

安全红线不变：列表不含正文/联系方式/提交人；深链只跳转、不改变写权限；目标仍必须来自原话。
"""
from __future__ import annotations

import json

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from .assistant.ops import intent, orchestrator, prompts, tools
from .models import Feedback

User = get_user_model()


class OpsSynonyms634Tests(SimpleTestCase):
    """短句/列表类问法：线上真实踩中过的 "看数据""运行数据" 不能再掉兜底。"""

    def test_short_data_questions_route_to_stats(self):
        for question in ('看数据', '运行数据', '数据概览', '数据情况', '最近数据', '数据怎么样'):
            with self.subTest(question=question):
                self.assertIn('stats', intent.detect(question), question)

    def test_short_health_questions_route_to_health(self):
        for question in ('最近怎么样', '系统怎么样', '系统还好吗', '最近如何'):
            with self.subTest(question=question):
                self.assertIn('health', intent.detect(question), question)

    def test_feedback_list_questions_still_route_to_feedback(self):
        for question in ('待处理反馈有哪些', '待处理反馈列表', '反馈列表',
                         '列出前 5 条待处理反馈', '已处理的反馈有哪些',
                         '待处理反馈前几条', '反馈明细'):
            with self.subTest(question=question):
                self.assertIn('feedback', intent.detect(question), question)

    def test_correction_feedback_list_does_not_become_overview(self):
        """识别纠错反馈列表属于样本/误判语境，不补 feedback 概览。"""
        self.assertNotIn('feedback', intent.detect('识别纠错反馈有哪些'))

    def test_plan_includes_overview_and_pending_list(self):
        plan = orchestrator._plan(['feedback'], '待处理反馈有哪些')
        self.assertEqual([name for name, _args in plan], ['get_feedback_overview', 'list_feedback'])
        self.assertEqual(dict(plan)['list_feedback'].get('status'), 'pending')

    def test_plan_status_and_limit_follow_the_question(self):
        resolved = dict(orchestrator._plan(['feedback'], '已处理的反馈前 5 条'))
        self.assertEqual(resolved['list_feedback'].get('status'), 'resolved')
        self.assertEqual(resolved['list_feedback'].get('limit'), 5)
        processing = dict(orchestrator._plan(['feedback'], '处理中的反馈有哪些'))
        self.assertEqual(processing['list_feedback'].get('status'), 'processing')
        default = dict(orchestrator._plan(['feedback'], '现在有多少条反馈'))
        self.assertEqual(default['list_feedback'].get('status'), 'pending')
        self.assertNotIn('limit', default['list_feedback'])


class OpsFeedbackList634Tests(TestCase):
    """`list_feedback`：只回编号/类型/时间/是否带图/是否识别纠错，不泄露正文与联系方式。"""

    def setUp(self):
        self.user = User.objects.create_user(
            username='zz_fb634_owner', password='pw12345678')
        self.old = Feedback.objects.create(
            category='suggestion', status='pending', user=self.user,
            suggestion='旧建议正文不能进模型', contact='13800001111')
        self.new = Feedback.objects.create(
            category='bug', status='pending',
            suggestion='新问题正文不能进模型', image='feedback_images/zz634.png')
        self.recog = Feedback.objects.create(
            category='recognition', status='pending',
            disease_name='苹果黑星病', is_correct=False)
        self.processing = Feedback.objects.create(
            category='suggestion', status='processing')
        self.resolved = Feedback.objects.create(
            category='other', status='resolved')

    def _json(self, value):
        return json.dumps(value, ensure_ascii=False, default=str)

    def test_defaults_to_pending_newest_first(self):
        result = tools.list_feedback()
        self.assertTrue(result.ok, result.error)
        data = result.data
        self.assertEqual(data['status'], 'pending')
        self.assertEqual(data['status_label'], '待处理')
        self.assertEqual([row['id'] for row in data['items']],
                         [self.recog.id, self.new.id, self.old.id])
        self.assertEqual(data['total'], 3)
        self.assertEqual(data['returned'], 3)
        self.assertEqual(data['remaining'], 0)
        # 第 634 批补：当前状态自己的类型分布与带图数（不是 overview 的全部状态合计）
        self.assertEqual(data['by_category'],
                         {'suggestion': 1, 'bug': 1, 'recognition': 1, 'other': 0})
        self.assertEqual(data['with_image'], 1)
        overview = tools.get_feedback_overview(30).data
        self.assertIn('全部状态', overview['by_category_scope'])
        by_id = {row['id']: row for row in data['items']}
        self.assertTrue(by_id[self.new.id]['has_image'])
        self.assertFalse(by_id[self.old.id]['has_image'])
        self.assertEqual(by_id[self.new.id]['category'], 'bug')
        self.assertEqual(by_id[self.new.id]['category_label'], '问题反馈')
        self.assertTrue(by_id[self.recog.id]['is_recognition'])
        self.assertFalse(by_id[self.recog.id]['is_correct'])
        self.assertRegex(by_id[self.old.id]['created'], r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$')

    def test_never_exposes_content_contact_or_username(self):
        blob = self._json(tools.list_feedback().data) + self._json(tools.list_feedback().evidence)
        for secret in ('旧建议正文', '新问题正文', '13800001111', 'zz_fb634_owner'):
            self.assertNotIn(secret, blob, secret)

    def test_limit_and_remaining(self):
        result = tools.list_feedback('pending', 2)
        self.assertEqual(result.data['returned'], 2)
        self.assertEqual(result.data['limit'], 2)
        self.assertEqual(result.data['remaining'], 1)
        self.assertEqual(len(result.data['items']), 2)

    def test_status_filter(self):
        self.assertEqual([r['id'] for r in tools.list_feedback('resolved').data['items']],
                         [self.resolved.id])
        self.assertEqual([r['id'] for r in tools.list_feedback('processing').data['items']],
                         [self.processing.id])
        self.assertEqual(tools.list_feedback('processing').data['total'], 1)

    def test_invalid_status_falls_back_to_pending_and_limit_is_clamped(self):
        result = tools.list_feedback('nonsense', 0)
        self.assertEqual(result.data['status'], 'pending')
        self.assertEqual(result.data['limit'], 1)
        self.assertEqual(result.data['returned'], 1)
        big = tools.list_feedback('pending', 999)
        self.assertEqual(big.data['limit'], 20)

    def test_empty_list_is_clear(self):
        Feedback.objects.filter(status='pending').delete()
        result = tools.list_feedback('pending')
        self.assertTrue(result.ok)
        self.assertEqual(result.data['total'], 0)
        self.assertEqual(result.data['items'], [])
        self.assertEqual(result.data['returned'], 0)
        self.assertIn('没有', result.evidence[0]['lines'][0])

    def test_evidence_lists_ids_for_human_check(self):
        result = tools.list_feedback('pending')
        evidence = result.evidence[0]
        self.assertIn('待处理反馈', evidence['title'])
        joined = '\n'.join(evidence['lines'])
        self.assertIn(f'#{self.old.id}', joined)
        self.assertIn('带图', joined)
        self.assertIn('识别纠错', joined)

    def test_tool_registered_and_schema_covered(self):
        self.assertIn('list_feedback', tools.TOOLS)
        # 第 642 批：+ get_feedback_detail（T2 反馈详情/回复草稿），13 → 14
        self.assertEqual(len(tools.TOOLS), 14)
        from .assistant.agent import tools as agent_tools
        names = {item['function']['name'] for item in agent_tools.read_schemas()}
        self.assertEqual(names, set(tools.TOOLS))


class OpsLinks634Tests(SimpleTestCase):
    """能力边界深链 + 意图下一步链接（只导流，不改写权限）。"""

    def test_capability_user_link_includes_search_target(self):
        links = prompts.unsupported_links('帮我把 test 用户停用', '停用')
        self.assertEqual(links, [{
            'key': 'users_search', 'label': '前往用户管理（已搜 test）',
            'to': '/admin/users?search=test',
        }])

    def test_username_variants(self):
        cases = {
            '把 test 用户停用': 'test',
            '把用户 test 停用': 'test',
            '停用用户 alice_01': 'alice_01',
            '把 `bob-2` 用户禁用': 'bob-2',
        }
        for question, target in cases.items():
            with self.subTest(question=question):
                links = prompts.unsupported_links(question, '停用')
                self.assertEqual(links[0]['to'], f'/admin/users?search={target}')
                self.assertIn(target, links[0]['label'])

    def test_no_target_gives_plain_users_link(self):
        links = prompts.unsupported_links('停用用户', '停用')
        self.assertEqual(links, [{'key': 'users', 'label': '前往用户管理', 'to': '/admin/users'}])

    def test_target_cannot_inject_extra_query(self):
        links = prompts.unsupported_links('把 test&role=ADMIN 用户停用', '停用')
        self.assertEqual(len(links), 1)
        self.assertNotIn('role=ADMIN', links[0]['to'])
        self.assertNotIn('&', links[0]['to'])

    def test_delete_links_by_target(self):
        feedback = prompts.unsupported_links('把反馈 #12 删了', '删了')
        self.assertEqual(feedback[0]['to'], '/admin/feedback')
        posts = prompts.unsupported_links('把帖子 #12 删了', '删了')
        self.assertEqual(posts[0]['to'], '/admin/content?tab=posts')
        comments = prompts.unsupported_links('把评论 #12 删了', '删了')
        self.assertEqual(comments[0]['to'], '/admin/content?tab=comments')
        user = prompts.unsupported_links('删除 test 用户', '删除')
        self.assertEqual(user[0]['to'], '/admin/users?search=test')

    def test_config_has_no_forced_link(self):
        self.assertEqual(prompts.unsupported_links('把阈值改一下', '改阈值'), [])
        self.assertEqual(prompts.unsupported_links('重启一下服务', '重启'), [])

    def test_english_labels(self):
        user = prompts.unsupported_links('帮我把 test 用户停用', '停用', lang='en')
        self.assertEqual(user[0]['label'], 'Open User management (search: test)')
        posts = prompts.unsupported_links('把帖子 #12 删了', '删了', lang='en')
        self.assertEqual(posts[0]['label'], 'Open Content management (posts)')
        feedback = prompts.unsupported_links('把反馈 #12 删了', '删了', lang='en')
        self.assertEqual(feedback[0]['label'], 'Open feedback management')

    def test_intent_links_zh(self):
        self.assertEqual(orchestrator._intent_links(['feedback'], 'zh'), [{
            'key': 'feedback_pending', 'label': '查看待处理反馈',
            'to': '/admin/feedback?status=pending',
        }])
        self.assertEqual(orchestrator._intent_links(['users'], 'zh')[0]['to'], '/admin/users')
        self.assertEqual(orchestrator._intent_links(['health'], 'zh')[0]['to'], '/admin/health')
        self.assertEqual(orchestrator._intent_links(['audit'], 'zh')[0]['to'], '/admin/health?tab=audit')
        self.assertEqual(orchestrator._intent_links(['stats'], 'zh')[0]['to'], '/admin/dashboard')
        self.assertEqual(orchestrator._intent_links(['samples', 'errors'], 'zh'),
                         [{'key': 'feedback', 'label': '打开反馈管理', 'to': '/admin/feedback'}])

    def test_intent_links_dedupe_and_english(self):
        self.assertEqual(len(orchestrator._intent_links(['health', 'trend'], 'zh')), 1)
        self.assertEqual(orchestrator._intent_links(['health'], 'en')[0]['label'], 'Open system health')
        self.assertEqual(orchestrator._intent_links(['howto'], 'zh'), [])
        self.assertEqual(orchestrator._intent_links([], 'zh'), [])

    def test_meta_and_done_carry_links(self):
        payload = {'links': [{'key': 'x', 'label': 'L', 'to': '/admin/feedback'}]}
        self.assertEqual(orchestrator._done(payload)['links'], payload['links'])
        self.assertEqual(orchestrator._meta(payload)['links'], payload['links'])
        self.assertEqual(orchestrator._done({})['links'], [])


class OpsFollowupApi634Tests(APITestCase):
    """接口层：反馈问题 → 概览 + 列表 + 下一步按钮；能力边界 → 带参数深链。"""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='zz_fb634_admin', password='pw12345678', role='ADMIN',
            is_staff=True, is_superuser=True)
        self.client.force_authenticate(self.admin)
        self.url = reverse('admin-assistant-ops-ask')
        self.f1 = Feedback.objects.create(
            category='bug', status='pending', suggestion='页面很慢',
            image='feedback_images/zz634.png')
        self.f2 = Feedback.objects.create(
            category='suggestion', status='pending')
        self.f_done = Feedback.objects.create(
            category='other', status='resolved')

    def _ask(self, question, lang='zh'):
        response = self.client.post(self.url, {'question': question, 'lang': lang}, format='json')
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_feedback_answer_lists_ids_and_has_next_step_link(self):
        body = self._ask('待处理的反馈有多少条？')
        self.assertEqual(body['intent'], 'feedback')
        self.assertEqual([item['name'] for item in body['tools']],
                         ['get_feedback_overview', 'list_feedback'])
        answer = body['answer']
        self.assertIn(f'#{self.f1.id}', answer)
        self.assertIn(f'#{self.f2.id}', answer)
        self.assertNotIn(f'#{self.f_done.id}', answer)
        self.assertIn('反馈共', answer)
        self.assertIn('全部状态合计', answer, '概览的类型分布要标明是全部状态，不能说成待处理')
        self.assertIn('其中带图', answer)
        self.assertEqual(body['links'], [{
            'key': 'feedback_pending', 'label': '查看待处理反馈',
            'to': '/admin/feedback?status=pending',
        }])

    def test_resolved_question_requests_resolved_list(self):
        body = self._ask('已处理的反馈有哪些？')
        self.assertEqual(body['intent'], 'feedback')
        self.assertIn(f'#{self.f_done.id}', body['answer'])
        self.assertNotIn(f'#{self.f1.id}', body['answer'])
        self.assertEqual(body['links'][0]['to'], '/admin/feedback?status=pending')

    def test_list_never_leaks_feedback_body_into_answer(self):
        body = self._ask('待处理的反馈有哪些？')
        self.assertNotIn('页面很慢', body['answer'])
        self.assertNotIn('页面很慢', json.dumps(body, ensure_ascii=False))

    @override_settings(LLM_ENABLED=True)
    def test_llm_answer_still_carries_links(self):
        from unittest import mock

        from .assistant import llm

        def fake_chat(messages, **kwargs):
            return llm.ChatResult(text=(
                '待处理反馈共 2 条，最近两条：\n'
                f'- #{self.f1.id} · 问题反馈 · 带图\n- #{self.f2.id} · 功能建议'))
        with mock.patch.object(llm, 'enabled', return_value=True), \
                mock.patch.object(llm, 'chat', side_effect=fake_chat):
            body = self._ask('待处理的反馈有多少条？')
        self.assertFalse(body['degraded'])
        self.assertIn(f'#{self.f1.id}', body['answer'])
        self.assertEqual(body['links'][0]['to'], '/admin/feedback?status=pending')

    def test_short_data_question_no_longer_no_intent(self):
        for question in ('运行数据', '看数据'):
            with self.subTest(question=question):
                body = self._ask(question)
                self.assertEqual(body['intent'], 'stats')
                self.assertEqual([item['name'] for item in body['tools']], ['get_ops_stats'])
                self.assertNotEqual(body['degrade_reason'], 'no_intent')
                self.assertEqual(body['links'][0]['to'], '/admin/dashboard')

    def test_normal_intents_have_next_step_links(self):
        for question, expected in (
            ('现在有多少个用户', '/admin/users'),
            ('系统健康现在什么状态？', '/admin/health'),
            ('这周谁删了帖子？', '/admin/health?tab=audit'),
            ('最近的识别量统计是多少？', '/admin/dashboard'),
        ):
            with self.subTest(question=question):
                body = self._ask(question)
                self.assertTrue(body['links'], body)
                self.assertEqual(body['links'][0]['to'], expected)

    def test_capability_user_link(self):
        body = self._ask('帮我把 test 用户停用')
        self.assertEqual(body['intent'], 'capability')
        self.assertEqual(body['tools'], [])
        self.assertEqual(body['links'], [{
            'key': 'users_search', 'label': '前往用户管理（已搜 test）',
            'to': '/admin/users?search=test',
        }])
        self.assertIn('用户管理', body['answer'])

    def test_capability_links_by_target(self):
        cases = {
            '把反馈 #12 删了': ('feedback', '/admin/feedback'),
            '把帖子 #12 删了': ('content_posts', '/admin/content?tab=posts'),
            '把评论 #12 删了': ('content_comments', '/admin/content?tab=comments'),
        }
        for question, (key, to) in cases.items():
            with self.subTest(question=question):
                body = self._ask(question)
                self.assertEqual(body['intent'], 'capability')
                self.assertTrue(body['links'], body)
                self.assertEqual(body['links'][0]['key'], key)
                self.assertEqual(body['links'][0]['to'], to)

    def test_capability_config_has_no_link(self):
        body = self._ask('把阈值改一下')
        self.assertEqual(body['intent'], 'capability')
        self.assertEqual(body['links'], [])

    def test_english_capability_link_label(self):
        body = self._ask('帮我把 test 用户停用', lang='en')
        self.assertEqual(body['intent'], 'capability')
        self.assertEqual(body['links'][0]['label'], 'Open User management (search: test)')
        self.assertEqual(body['links'][0]['to'], '/admin/users?search=test')
