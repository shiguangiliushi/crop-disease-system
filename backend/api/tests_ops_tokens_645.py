"""第 645 批：运维助手 token 计量补齐（写操作规划 / Agent 多轮 / 流式耗时 / 看板）。

审计（2026-12-22）指出：
  · 仅默认读链路最后一次 `llm.chat()` 的 usage 落库；写操作规划调了模型却丢弃 usage；
  · 实验性 Agent 多轮调用未汇总 usage；流式 `usage.latency_ms` 恒 0；
  · 运维看板没有 token 卡片；`_token_totals` 在 SQLite JSON 聚合失败时只扫最近 500 条。

本批不改"用量必须来自 provider"的口径（不估算、不写死）；只把已经拿到的真实 usage 完整归集：
  · 写操作规划：`_run_action()` 返回 `(is_action, result, usage, model)`，含"模型拒答/多调用/校验拒绝"；
  · Agent：runner 汇总每轮 AIMessage 的 `usage_metadata`（input/output/latency/model_calls），
    `ask_with_agent` 落库；verify_failed 降级也保留已产生的 usage；
  · 流式：`llm.chat_stream` 最后事件带 `latency_ms`；orchestrator 另加耗时兜底；verify_failed 保留 usage；
  · 汇总：`OpsAssistantTurn.prompt_tokens/completion_tokens` 整数字段（迁移 0097 回填历史），
    `_token_totals` 输出 prompt/completion/total/turns_with_usage/coverage_rate（不再受 500 条扫描限制）。
"""
from __future__ import annotations

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from langchain_core.messages import AIMessage
from rest_framework.test import APIClient

from .assistant import llm
from .assistant.agent import runner as agent_runner
from .assistant.agent.runner import run_agent
from .assistant.ops import orchestrator
from .models import Feedback, PestInfo
from .models_assistant_ops import OpsAssistantTurn
from .tests_agent import ScriptedModel, _tool_call
from .views_assistant_ops import _token_totals

User = get_user_model()
ASK_URL = '/api/admin/assistant/ops/ask/'
STREAM_URL = '/api/admin/assistant/ops/ask/stream/'


def make_admin(username='zz_tok645_admin'):
    return User.objects.create_user(
        username=username, password='pw12345678', role='ADMIN',
        is_staff=True, is_superuser=True)


def parse_events(response):
    raw = b''.join(response.streaming_content).decode('utf-8')
    events = []
    for block in raw.split('\n\n'):
        if not block.strip():
            continue
        name, data = '', ''
        for line in block.split('\n'):
            if line.startswith('event:'):
                name = line[6:].strip()
            elif line.startswith('data:'):
                data += line[5:].strip()
        events.append((name, json.loads(data) if data else None))
    return events


class ActionPlanningUsage645Tests(TestCase):
    """写操作规划那次 `llm.chat(tools=...)` 的 provider usage 不再丢弃。"""

    def setUp(self):
        self.admin = make_admin()
        pest = PestInfo.objects.filter(name='苹果黑腐病').first()
        if pest is None:
            pest = PestInfo.objects.create(
                name='苹果黑腐病', crop_type='苹果', english_identifier='Apple___Black_rot_645')
        self.feedback = Feedback.objects.create(
            category='recognition', status='pending', is_correct=False,
            disease_name='苹果黑腐病', corrected_pest=pest)
        self.client_auth = APIClient()
        self.client_auth.force_authenticate(self.admin)

    def _ask(self, question):
        resp = self.client_auth.post(ASK_URL, {'question': question}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        return resp.json()

    def test_model_planned_write_records_usage_and_model(self):
        def fake_chat(messages, **kwargs):
            return llm.ChatResult(
                text='', model='stub-write-model', prompt_tokens=111, completion_tokens=22,
                latency_ms=333, tool_calls=[llm.ToolCall(
                    id='c1', name='verify_feedback_sample',
                    arguments={'feedback_id': self.feedback.id, 'verify_status': 'confirmed'},
                )],
            )

        with patch.object(llm, 'enabled', return_value=True), \
                patch.object(llm, 'chat', new=fake_chat):
            data = self._ask(f'把 {self.feedback.id} 号那条反馈标成已核实')

        self.assertIn('已执行', data['answer'])
        self.assertEqual(data['usage'], {
            'prompt_tokens': 111, 'completion_tokens': 22, 'latency_ms': 333,
        })
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.usage, data['usage'])
        self.assertEqual(turn.prompt_tokens, 111)
        self.assertEqual(turn.completion_tokens, 22)
        self.assertEqual(turn.model, 'stub-write-model')
        self.assertEqual(turn.intent, 'action')
        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.verify_status, 'confirmed')

    def test_model_planned_refusal_still_records_usage(self):
        def fake_chat(messages, **kwargs):
            return llm.ChatResult(
                text='', model='stub-write-model', prompt_tokens=40, completion_tokens=5,
                latency_ms=20, tool_calls=[],
            )

        with patch.object(llm, 'enabled', return_value=True), \
                patch.object(llm, 'chat', new=fake_chat):
            data = self._ask(f'把 {self.feedback.id} 号那条反馈标成已核实')

        self.assertTrue(data['degraded'])
        self.assertEqual(data['usage']['prompt_tokens'], 40)
        self.assertEqual(data['usage']['completion_tokens'], 5)
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.prompt_tokens, 40)
        self.assertEqual(turn.completion_tokens, 5)
        self.assertEqual(turn.model, 'stub-write-model')
        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.verify_status, 'pending')

    def test_rule_based_write_has_no_model_usage(self):
        data = self._ask(f'把反馈 #{self.feedback.id} 标为已处理')
        self.assertEqual(data['usage'], {})
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.usage, {})
        self.assertEqual(turn.prompt_tokens, 0)
        self.assertEqual(turn.completion_tokens, 0)
        self.assertEqual(turn.model, '')
        self.feedback.refresh_from_db()
        self.assertEqual(self.feedback.status, 'resolved')


class StreamUsage645Tests(TestCase):
    def setUp(self):
        self.admin = make_admin('zz_tok645_stream')
        self.client_auth = APIClient()
        self.client_auth.force_authenticate(self.admin)

    def _stream(self, question):
        resp = self.client_auth.post(STREAM_URL, {'question': question}, format='json')
        self.assertEqual(resp.status_code, 200)
        return parse_events(resp)

    def test_stream_records_usage_and_nonzero_latency_even_without_provider_latency(self):
        def fake_stream(messages, **kwargs):
            yield {'text': '系统运行正常。'}
            yield {'usage': {'prompt_tokens': 21, 'completion_tokens': 7}}
            yield {'model': 'stub-stream', 'finish_reason': 'stop'}  # 故意不带 latency_ms

        with patch.object(llm, 'enabled', return_value=True), \
                patch.object(llm, 'chat_stream', new=fake_stream):
            events = self._stream('系统健康现在什么状态')

        done = events[-1][1]
        self.assertEqual(done['usage']['prompt_tokens'], 21)
        self.assertEqual(done['usage']['completion_tokens'], 7)
        self.assertGreater(done['usage']['latency_ms'], 0, '缺 provider latency 时用流式调用耗时兜底')
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.usage, done['usage'])
        self.assertEqual(turn.prompt_tokens, 21)
        self.assertEqual(turn.completion_tokens, 7)
        self.assertEqual(turn.model, 'stub-stream')

    def test_stream_verify_failed_keeps_usage(self):
        def fake_stream(messages, **kwargs):
            yield {'text': '**结论**：共有 999 项问题需要处理。'}
            yield {'usage': {'prompt_tokens': 13, 'completion_tokens': 4}}
            yield {'model': 'stub-stream', 'finish_reason': 'stop', 'latency_ms': 7}

        with patch.object(llm, 'enabled', return_value=True), \
                patch.object(llm, 'chat_stream', new=fake_stream):
            events = self._stream('系统健康现在有几项红')

        done = events[-1][1]
        self.assertTrue(done['degraded'])
        self.assertEqual(done['degrade_reason'], 'verify_failed')
        self.assertEqual(done['usage'], {
            'prompt_tokens': 13, 'completion_tokens': 4, 'latency_ms': 7,
        })
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.usage, done['usage'])
        self.assertEqual(turn.prompt_tokens, 13)
        self.assertEqual(turn.completion_tokens, 4)

    @override_settings(
        LLM_ENABLED=True, LLM_API_URL='https://example.invalid/v1',
        LLM_API_KEY='sk-test', LLM_MODEL='deepseek-chat',
    )
    def test_chat_stream_final_event_carries_latency_ms(self):
        sse_lines = [
            'data: ' + json.dumps({'model': 'deepseek-flash', 'choices': [
                {'delta': {'content': '你好'}, 'finish_reason': None}]}),
            'data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]}),
            'data: ' + json.dumps({'usage': {'prompt_tokens': 5, 'completion_tokens': 2}}),
            'data: [DONE]',
        ]

        class FakeResp:
            status_code = 200
            text = ''

            def iter_lines(self, decode_unicode=True):
                return iter(sse_lines)

            def close(self):
                pass

        with patch.object(llm, 'enabled', return_value=True), \
                patch.object(llm.requests, 'post', return_value=FakeResp()):
            events = list(llm.chat_stream([{'role': 'user', 'content': 'hi'}], temperature=0))

        final = events[-1]
        self.assertEqual(final['model'], 'deepseek-flash')
        self.assertEqual(final['finish_reason'], 'stop')
        self.assertIn('latency_ms', final)
        self.assertIsInstance(final['latency_ms'], int)
        self.assertGreaterEqual(final['latency_ms'], 0)
        usage_events = [e for e in events if 'usage' in e]
        self.assertEqual(usage_events[-1]['usage'], {'prompt_tokens': 5, 'completion_tokens': 2})


class AgentUsage645Tests(TestCase):
    def test_run_agent_sums_multi_step_usage(self):
        model = ScriptedModel(script=[
            AIMessage(content='', tool_calls=[_tool_call('search_ops_docs', {'query': '备份'})],
                      usage_metadata={'input_tokens': 30, 'output_tokens': 10, 'total_tokens': 40},
                      response_metadata={'model': 'agent-model', 'latency_ms': 100}),
            AIMessage(content='备份在 backups/ 目录，按日期命名。',
                      usage_metadata={'input_tokens': 50, 'output_tokens': 20, 'total_tokens': 70},
                      response_metadata={'model': 'agent-model', 'latency_ms': 80}),
        ])
        result = run_agent(question='备份放哪', model=model)
        self.assertEqual(result['usage'], {
            'prompt_tokens': 80, 'completion_tokens': 30, 'latency_ms': 180, 'model_calls': 2,
        })
        self.assertEqual(result['model'], 'agent-model')

    def test_ask_with_agent_persists_usage(self):
        admin = make_admin('zz_tok645_agent')
        outcome = {
            'answer': '系统健康正常。', 'degraded': '', 'results': [], 'pending': None,
            'token': '', 'usage': {
                'prompt_tokens': 80, 'completion_tokens': 30,
                'latency_ms': 180, 'model_calls': 2,
            }, 'model': 'agent-model',
        }
        with patch.object(agent_runner, 'run_agent', return_value=outcome), \
                patch.object(orchestrator, '_agent_slot', return_value=True), \
                patch.object(orchestrator, '_release_agent_slot'):
            payload = orchestrator.ask_with_agent(user=admin, question='系统健康现在什么状态')
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.usage, outcome['usage'])
        self.assertEqual(turn.prompt_tokens, 80)
        self.assertEqual(turn.completion_tokens, 30)
        self.assertEqual(turn.model, 'agent-model')
        self.assertEqual(payload['usage'], outcome['usage'])

    def test_ask_with_agent_verify_failed_keeps_usage(self):
        admin = make_admin('zz_tok645_agent_bad')
        outcome = {
            'answer': '共有 999 项问题需要处理。', 'degraded': '', 'results': [], 'pending': None,
            'token': '', 'usage': {'prompt_tokens': 60, 'completion_tokens': 9, 'latency_ms': 70,
                                   'model_calls': 1}, 'model': 'agent-model',
        }
        with patch.object(agent_runner, 'run_agent', return_value=outcome), \
                patch.object(orchestrator, '_agent_slot', return_value=True), \
                patch.object(orchestrator, '_release_agent_slot'):
            payload = orchestrator.ask_with_agent(user=admin, question='系统健康现在有几项红')
        self.assertTrue(payload['degraded'])
        self.assertEqual(payload['degrade_reason'], 'verify_failed')
        self.assertEqual(payload['usage']['prompt_tokens'], 60)
        turn = OpsAssistantTurn.objects.latest('id')
        self.assertEqual(turn.usage['prompt_tokens'], 60)
        self.assertEqual(turn.prompt_tokens, 60)
        self.assertEqual(turn.model, 'agent-model')


class TokenTotals645Tests(TestCase):
    def test_save_syncs_token_columns_and_totals_include_coverage(self):
        first = OpsAssistantTurn.objects.create(
            question='q1', answer='a1', usage={'prompt_tokens': 100, 'completion_tokens': 20})
        second = OpsAssistantTurn.objects.create(
            question='q2', answer='a2', usage={'prompt_tokens': 50, 'completion_tokens': 10})
        OpsAssistantTurn.objects.create(question='q3', answer='a3', usage={})  # 规则/降级
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.prompt_tokens, first.completion_tokens), (100, 20))
        self.assertEqual((second.prompt_tokens, second.completion_tokens), (50, 10))
        totals = _token_totals(OpsAssistantTurn.objects.all())
        self.assertEqual(totals, {
            'prompt': 150, 'completion': 30, 'total': 180,
            'turns_with_usage': 2, 'coverage_rate': round(2 / 3, 4),
        })

    def test_token_totals_not_limited_to_500_rows(self):
        """SQL 聚合整数字段后不再受旧 Python 兜底的 500 条扫描上限影响。"""
        OpsAssistantTurn.objects.bulk_create([
            OpsAssistantTurn(question=f'q{i}', answer='', prompt_tokens=1, completion_tokens=0)
            for i in range(510)
        ])
        totals = _token_totals(OpsAssistantTurn.objects.all())
        self.assertEqual(totals['prompt'], 510)
        self.assertEqual(totals['turns_with_usage'], 510)
        self.assertEqual(totals['coverage_rate'], 1.0)
