"""系统助手「像不像管理员助手」的回归（第 630 批）。

对应 5 个线上真实槽点（本地库 18 条问答记录里能直接看到）：

1. "现在有多少个用户" 没工具可查 → 回"不在我能查的范围内"；
2. "帮我把 test 用户停用" 命中 audit 的「停用」→ 甩一段 7 天审计汇总；
3. 读链路提示词写死四段式 + 自称只读，和页面"可逆写"自相矛盾；
4. "备份过期了该怎么恢复？" 只拿到 90 字片段，给不出 `backend_restore` 步骤；
5. 用户/反馈概览缺失、`CAN_ASK` 承诺的与真实工具不一致。

这一组用例钉住"第 630 批之后"的行为，防止改回去。
"""
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APITestCase

from .assistant.ops import intent, orchestrator, prompts, tools, verify

User = get_user_model()


class OpsIntent630Tests(SimpleTestCase):
    """路由：用户/反馈概览要能命中；不支持的写请求不落读意图；audit 的「停用」收窄。"""

    def test_user_count_questions_route_to_users(self):
        for question in ('现在有多少个用户', '用户总数是多少', '现在有多少用户',
                         '新增用户多少', '有多少用户被停用'):
            with self.subTest(question=question):
                self.assertIn('users', intent.detect(question), question)

    def test_feedback_overview_questions_route_to_feedback(self):
        for question in ('现在有多少条反馈', '待处理的反馈有多少条', '反馈概览',
                         '反馈总数统计'):
            with self.subTest(question=question):
                self.assertIn('feedback', intent.detect(question), question)

    def test_training_feedback_does_not_route_to_feedback_overview(self):
        """"识别纠错反馈有多少条"是样本/误判语境，不该多查一个反馈总览。"""
        self.assertNotIn('feedback', intent.detect('识别纠错反馈有多少条'))

    def test_bare_disable_keyword_no_longer_routes_to_audit(self):
        """"帮我把 test 用户停用" 曾经命中 audit → 甩审计汇总（答非所问）。"""
        self.assertNotIn('audit', intent.detect('帮我把 test 用户停用'))
        self.assertEqual(intent.unsupported_request('帮我把 test 用户停用'), '停用')

    def test_audit_still_answers_who_disabled(self):
        self.assertIn('audit', intent.detect('这周谁停用了用户'))
        self.assertIsNone(intent.unsupported_request('这周谁停用了用户'))
        self.assertIn('audit', intent.detect('停用记录在哪看'))

    def test_unsupported_write_requests_are_recognised(self):
        cases = {
            '帮我把 test 用户停用': '停用',
            '把 test 用户停用': '停用',
            '停用 test 用户': '停用',
            '把测试用户禁用掉': '禁用',
            '删除帖子 #12': '删除',
            '把反馈 #12 删了': '删了',
            '帮我把这个用户封禁': '封禁',
            '重启一下服务': '重启',
            '把阈值改一下': '改阈值',
        }
        for question, verb in cases.items():
            with self.subTest(question=question):
                self.assertEqual(intent.unsupported_request(question), verb, question)

    def test_supported_writes_are_not_treated_as_unsupported(self):
        for question in ('把反馈 #12 标为已处理', '把 #12 的样本标为已确认',
                         '回复 #12：已修复，请升级后重试'):
            with self.subTest(question=question):
                self.assertIsNone(intent.unsupported_request(question), question)

    def test_read_questions_about_disabled_users_are_not_requests(self):
        for question in ('有多少用户被停用', '现在有多少个用户', '这周谁停用了用户'):
            with self.subTest(question=question):
                self.assertIsNone(intent.unsupported_request(question), question)


class OpsTools630Tests(TestCase):
    """新工具 + 文档检索返回正文。"""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='exp_admin_630', password='pw12345678', role='ADMIN', is_staff=True)
        self.editor = User.objects.create_user(
            username='exp_editor_630', password='pw12345678', role='EDITOR')
        self.user = User.objects.create_user(
            username='exp_user_630', password='pw12345678')
        self.guest = User.objects.create_user(
            username='exp_guest_630', password='pw12345678', is_guest=True)
        self.disabled = User.objects.create_user(
            username='exp_disabled_630', password='pw12345678', is_active=False)

    def test_user_stats_counts(self):
        result = tools.get_user_stats(30)
        self.assertTrue(result.ok, result.error)
        data = result.data
        self.assertEqual(data['total_users'], 5)
        self.assertEqual(data['registered_users'], 4)
        self.assertEqual(data['guests'], 1)
        self.assertEqual(data['disabled'], 1)
        self.assertEqual(data['active_registered'], 3)
        self.assertEqual(data['by_role'], {'ADMIN': 1, 'EDITOR': 1, 'USER': 2})
        self.assertEqual(data['new_in_window'], 5)
        self.assertIn('note', data)

    def test_user_stats_never_exposes_account_identifiers(self):
        blob = str(tools.get_user_stats(30).data)
        for username in (self.admin.username, self.editor.username, self.user.username,
                         self.guest.username, self.disabled.username):
            self.assertNotIn(username, blob)
        self.assertNotIn('password', blob)

    def _feedback(self, **kwargs):
        from .models import Feedback

        defaults = {'category': 'suggestion', 'status': 'pending', 'disease_name': ''}
        defaults.update(kwargs)
        return Feedback.objects.create(**defaults)

    def test_feedback_overview_counts(self):
        self._feedback(category='recognition', status='pending')
        self._feedback(category='suggestion', status='pending')
        self._feedback(category='bug', status='processing')
        self._feedback(category='other', status='resolved')
        self._feedback(category='recognition', status='resolved')
        result = tools.get_feedback_overview(30)
        self.assertTrue(result.ok, result.error)
        data = result.data
        self.assertEqual(data['total'], 5)
        self.assertEqual(data['pending'], 2)
        self.assertEqual(data['processing'], 1)
        self.assertEqual(data['resolved'], 2)
        self.assertEqual(data['by_category'],
                         {'suggestion': 1, 'bug': 1, 'recognition': 2, 'other': 1})
        self.assertEqual(data['in_window'], 5)
        self.assertEqual(data['pending_in_window'], 2)

    def test_feedback_overview_hides_content_and_contact(self):
        self._feedback(category='bug', suggestion='我的手机号 13800000000，请联系我',
                       contact='13800000000')
        blob = str(tools.get_feedback_overview(30).data)
        self.assertNotIn('13800000000', blob)
        self.assertNotIn('请联系我', blob)

    def test_docs_recovery_query_returns_actionable_section(self):
        from django.conf import settings
        from pathlib import Path

        if not (Path(settings.BASE_DIR).parent / 'docs' / '备份与恢复.md').exists():
            self.skipTest('运维文档未随当前仓库分发（公开快照）')
        result = tools.search_ops_docs('备份过期了该怎么恢复？')
        self.assertTrue(result.ok, result.error)
        hits = result.data['hits']
        self.assertTrue(hits)
        top = hits[0]
        self.assertEqual(top['path'], 'docs/备份与恢复.md')
        self.assertIn('backend_restore', top['excerpt'], '必须给出真正的恢复命令，而不是只回 90 字片段')
        self.assertIn('--yes', top['excerpt'])
        self.assertGreaterEqual(len(top['excerpt']), 300, '正文太短就给不出步骤')
        # 过程/评测材料不再混进结果
        paths = [hit['path'] for hit in hits]
        self.assertFalse(any('评测/' in path or '工程变更记录（内部）' in path for path in paths), paths)
        # 问"怎么恢复"给操作步骤（而不是刚加的故障排查小节）；问"失败怎么排查"才给排查
        failure = tools.search_ops_docs('异地备份失败怎么排查')
        ftop = failure.data['hits'][0]
        self.assertEqual(ftop['path'], 'docs/备份与恢复.md')
        self.assertIn('排查', ftop['title'])

    def test_docs_search_defaults_to_three_sections_under_context_limit(self):
        result = tools.search_ops_docs('备份过期了该怎么恢复？')
        self.assertLessEqual(len(result.data['hits']), 3)
        for hit in result.data['hits']:
            self.assertLessEqual(len(hit['excerpt']), tools.DOC_EXCERPT_CHARS + 200)

    def test_docs_deploy_query_does_not_return_backup_commands_only(self):
        """问部署时，不能因为"备份文档命令多"就把它排第一（词面无关系的小节不加分）。"""
        from django.conf import settings
        from pathlib import Path

        if not (Path(settings.BASE_DIR).parent / 'docs' / '部署手册（内部）').exists():
            self.skipTest('运维文档未随当前仓库分发（公开快照）')
        result = tools.search_ops_docs('怎么部署')
        top = result.data['hits'][0]
        self.assertNotEqual(top['path'], 'docs/备份与恢复.md')
        self.assertIn('部署', top['path'] + top['title'])

    def test_compose_mounts_docs_where_tools_read_them(self):
        """第 630 批（线上实测踩到的坑）：容器内 BASE_DIR=/app → DOCS_ROOT=/docs。

        compose 不挂 `./docs:/docs:ro` 的话，本地测试（仓库里有 docs/）全绿，
        线上容器里却永远"文档检索没命中"——"备份过期了该怎么恢复"给不出步骤。
        """
        from pathlib import Path

        from django.conf import settings

        compose = (Path(settings.BASE_DIR).parent / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn('./docs:/docs:ro', compose)
        self.assertEqual(tools.DOCS_ROOT, Path(settings.BASE_DIR).parent / 'docs')


class OpsPrompt630Tests(SimpleTestCase):
    """提示词：不再强制四段式、不再自称只读；能力边界与真实工具一致。"""

    def test_read_prompt_is_conversational_and_states_real_boundaries(self):
        text = prompts.SYSTEM_PROMPT
        self.assertNotIn('输出结构（固定', text)
        self.assertNotIn('**证据**：', text)
        self.assertNotIn('我是只读', text)
        self.assertNotIn('不得建议任何写库', text)
        self.assertIn('2–4 句', text)
        self.assertIn('可逆写', text)
        self.assertIn('不能做', text)
        self.assertIn('用户概览', text)
        self.assertIn('反馈概览', text)
        self.assertIn('用户管理', text)
        self.assertIn('```bash', text, '命令引导用围栏代码块（前端按代码渲染）')

    def test_read_prompt_en_is_conversational(self):
        text = prompts.SYSTEM_PROMPT_EN
        self.assertNotIn('Output structure (fixed', text)
        self.assertTrue(text.startswith('You are the **admin-side system assistant**'))
        self.assertIn('2–4 sentences by default', text)
        self.assertIn('Reversible writes', text)
        self.assertIn('Cannot do', text)
        self.assertIn('user overview', text)
        self.assertIn('```bash', text)

    def test_doc_commands_can_be_quoted(self):
        """规则 3 必须允许引用检索到的文档里的恢复命令，否则"怎么做"会全被拦。"""
        for text in (prompts.SYSTEM_PROMPT, prompts.SYSTEM_PROMPT_EN):
            self.assertIn('backend_restore', text)
            self.assertIn('--yes', text)

    def test_can_ask_matches_real_capabilities(self):
        zh = prompts.CAN_ASK
        self.assertIn('用户概览', zh)
        self.assertIn('反馈概览', zh)
        self.assertIn('不能做', zh)
        self.assertIn('停用', zh)
        en = prompts.CAN_ASK_EN
        self.assertIn('user overview', en)
        self.assertIn('feedback overview', en)
        self.assertIn('Cannot do', en)

    def test_unsupported_answer_is_specific(self):
        account = prompts.unsupported_answer('停用')
        self.assertIn('不在助手的能力范围内', account)
        self.assertIn('停用不在助手的能力范围内', account, '模板拼接不留多余空格')
        self.assertNotIn('停用 不在', account)
        self.assertIn('用户管理', account)
        self.assertNotIn('审计汇总', account)
        delete = prompts.unsupported_answer('删了')
        self.assertIn('删除/清空类操作', delete)
        en = prompts.unsupported_answer('停用', lang='en')
        self.assertIn('User management', en)

    def test_whitelist_allows_commands_from_docs_but_blocks_invented_ones(self):
        doc_result = tools.ToolResult(
            name='search_ops_docs', ok=True,
            data={'hits': [{'path': 'docs/备份与恢复.md',
                            'excerpt': 'python manage.py backend_restore 20261004 --yes'}]})
        allowed = verify.allowed_commands([doc_result])
        cleaned, blocked = verify.block_commands(
            '先跑 python manage.py backend_restore 20261004 --yes，再跑 '
            'python manage.py purge_everything', allowed=allowed)
        self.assertEqual(blocked, ['purge_everything'])
        self.assertIn('backend_restore', cleaned)
        self.assertNotIn('purge_everything', cleaned)
        # 默认（不传 allowed）仍是静态白名单：文档命令不能被凭空引用
        cleaned2, blocked2 = verify.block_commands('python manage.py backend_restore x --yes')
        self.assertEqual(blocked2, ['backend_restore'])
        self.assertNotIn('backend_restore', cleaned2)


class OpsRouting630ApiTests(APITestCase):
    """接口层：路由与页面/提示词一致（LLM 关闭时走确定性降级，也应是正确的工具）。"""

    url = '/api/admin/assistant/ops/ask/'

    def setUp(self):
        self.admin = User.objects.create_user(
            username='exp_api_admin_630', password='pw12345678', role='ADMIN',
            is_staff=True, is_superuser=True)
        self.client.force_authenticate(self.admin)

    def _ask(self, question):
        response = self.client.post(self.url, {'question': question}, format='json')
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_user_count_uses_user_stats(self):
        body = self._ask('现在有多少个用户')
        self.assertEqual(body['intent'], 'users')
        self.assertEqual([item['name'] for item in body['tools']], ['get_user_stats'])
        self.assertTrue(body['degraded'], '未配模型的测试环境应走确定性降级')
        self.assertIn('总用户', body['answer'])

    def test_feedback_overview_uses_its_tool(self):
        body = self._ask('现在有多少条反馈')
        self.assertEqual(body['intent'], 'feedback')
        # 第 634 批：概览 + 最近待处理列表（只含编号/类型/时间）一起查，回答后面有可点的下一步
        self.assertEqual([item['name'] for item in body['tools']],
                         ['get_feedback_overview', 'list_feedback'])
        self.assertIn('反馈共', body['answer'])

    def test_unsupported_action_returns_capability_boundary_not_audit(self):
        body = self._ask('帮我把 test 用户停用')
        self.assertEqual(body['intent'], 'capability')
        self.assertEqual(body['tools'], [], '不支持的请求不许跑读工具（尤其不能查审计）')
        self.assertFalse(body['degraded'], '能力边界是准确回答，不算降级')
        self.assertIn('不在助手的能力范围内', body['answer'])
        self.assertIn('用户管理', body['answer'])
        self.assertNotIn('审计汇总', body['answer'])

    def test_delete_feedback_request_is_refused_with_guidance(self):
        body = self._ask('把反馈 #12 删了')
        self.assertEqual(body['intent'], 'capability')
        self.assertEqual(body['tools'], [])
        self.assertIn('删除/清空类操作不在这里执行', body['answer'])

    def test_audit_still_works_for_who_disabled(self):
        body = self._ask('这周谁停用了用户')
        self.assertEqual(body['intent'], 'audit')
        self.assertEqual([item['name'] for item in body['tools']], ['get_audit_summary'])

    @override_settings(LLM_ENABLED=True)
    def test_howto_answer_gets_recovery_steps_from_docs(self):
        """"备份过期了该怎么恢复？"：模型上下文里必须有文档正文 + 恢复命令。"""
        from unittest import mock

        from django.conf import settings
        from pathlib import Path

        from .assistant import llm

        if not (Path(settings.BASE_DIR).parent / 'docs' / '备份与恢复.md').exists():
            self.skipTest('运维文档未随当前仓库分发（公开快照）')

        captured = {}

        def fake_chat(messages, **kwargs):
            captured['messages'] = messages
            return llm.ChatResult(text=(
                '备份「过期」说明定时任务可能没跑。要恢复，先看有哪些备份，再按备份名恢复：\n'
                '```bash\ncd backend\npython manage.py backend_restore --list\n'
                'python manage.py backend_restore <备份名> --yes\n```'))
        # 不依赖本机 `.env` 是否配了 LLM_API_KEY：enabled 与 chat 一起打桩
        with mock.patch.object(llm, 'enabled', return_value=True), \
                mock.patch.object(llm, 'chat', side_effect=fake_chat):
            body = self._ask('备份过期了该怎么恢复？')

        prompt_blob = '\n'.join(m['content'] for m in captured['messages'])
        self.assertIn('backend_restore', prompt_blob)
        self.assertIn('--yes', prompt_blob)
        self.assertIn('docs/备份与恢复.md', prompt_blob)
        self.assertFalse(body['degraded'], body.get('degrade_reason'))
        self.assertTrue(body['verified'], '文档里的恢复命令应通过命令白名单，不能被隐藏')
        self.assertIn('backend_restore', body['answer'])
        self.assertIn('--yes', body['answer'])

    @override_settings(LLM_ENABLED=True)
    def test_system_prompt_sent_to_model_is_new_style(self):
        from unittest import mock

        from .assistant import llm

        captured = {}

        def fake_chat(messages, **kwargs):
            captured['messages'] = messages
            return llm.ChatResult(text='系统健康整体正常。')

        with mock.patch.object(llm, 'enabled', return_value=True), \
                mock.patch.object(llm, 'chat', side_effect=fake_chat):
            self._ask('系统健康现在什么状态？')
        system = captured['messages'][0]['content']
        self.assertIn('2–4 句', system)
        self.assertNotIn('输出结构（固定', system)
