"""工具证据压缩（第 454 批）的测试。

## 钉住线上那个 bug

问"系统健康现在什么状态"，助手答"用户相关计数无法给出" —— 健康接口明明返回了
`counts`。根因是把工具结果的 JSON **按字符**截到 3000：

- `sections`（30 多项检查）排在 `counts` 前面 → 切点落在 `counts` 中间；
- 模型读到半截 JSON，只能回答"拿不到"；更糟的是它会把"缺失"当成"没有数据"。

所以这里钉住四件事：
1. 小结果**原样**返回（不改变形状、不加噪声）；
2. 大结果压缩后**仍是合法 JSON**，且 `counts` 这类摘要字段必须活着；
3. 压缩过的结果要**显式标注**（模型才知道这是摘要，不会编造）；
4. 非 JSON 可序列化的值也要能处理（`default=str`）。
"""
import json

from django.test import SimpleTestCase

from api.assistant.ops.evidence import LIST_KEEP, compact


class CompactEvidenceTests(SimpleTestCase):
    def _big_health_payload(self):
        """模拟真实健康载荷：sections 很大、counts 排在后面。"""
        return {
            'ok': True,
            'level': 'ok',
            'problems': [],
            'warnings': ['两条生产开关提示'],
            'sections': [
                {
                    'title': f'第 {i} 节',
                    'items': [
                        {'level': 'ok', 'name': f'检查项 {i}-{j}', 'detail': 'x' * 120}
                        for j in range(6)
                    ],
                }
                for i in range(12)
            ],
            'counts': {'users': 20, 'detections': 142, 'pests': 38, 'posts': 33, 'feedback': 27},
            'runtime': {'python': '3.11.18', 'django': '5.2.18', 'debug': False},
        }

    def test_small_payload_is_untouched(self):
        payload = {'ok': True, 'level': 'ok', 'counts': {'users': 20}}
        text, truncated = compact(payload)
        self.assertFalse(truncated)
        self.assertEqual(json.loads(text), payload)

    def test_big_payload_stays_valid_json_and_keeps_counts(self):
        text, truncated = compact(self._big_health_payload(), limit=1200)
        self.assertTrue(truncated)
        # ① 必须是合法 JSON（按字符切的话这里会抛异常）
        data = json.loads(text.split('\n')[0])
        # ② 摘要字段必须活着 —— 这正是那个 bug 里被切掉的东西
        self.assertEqual(data['counts']['users'], 20)
        self.assertEqual(data['counts']['detections'], 142)
        self.assertEqual(data['level'], 'ok')
        # ③ 明显压缩过：模型必须知道这是摘要（压缩或仅摘要两种分支都算）
        self.assertTrue('压缩' in text or '摘要' in text, text)

    def test_large_list_is_capped_with_count(self):
        payload = {'items': [{'id': i} for i in range(50)]}
        text, truncated = compact(payload, limit=200)
        data = json.loads(text.split('\n')[0])
        self.assertTrue(truncated)
        self.assertEqual(len(data['items']), LIST_KEEP + 1)   # 末尾是"共 N 项"提示
        self.assertIn('共 50 项', data['items'][-1])

    def test_nonserializable_values_are_stringified(self):
        text, _truncated = compact({'when': object()})
        self.assertIn('object', text)

    def test_summary_only_branch_when_shrink_still_too_big(self):
        """压缩后仍超限：只保留摘要键，且仍然可解析或至少带说明。"""
        payload = {
            'counts': {'users': 20},
            'blob': ['y' * 200 for _ in range(50)],
        }
        text, truncated = compact(payload, limit=120)
        self.assertTrue(truncated)
        self.assertIn('仅保留摘要字段', text)
        self.assertIn('"users":20', text.replace(' ', ''))


class CompactedFlagTests(SimpleTestCase):
    """第 555 批：上下文有没有被压缩，接口与页面必须知道。

    压缩后模型看到的是摘要（`compact()` 会在文本里注明，但答案里常常不复述）。
    用户看到"查不到某数据"时，很可能是"被截断在摘要之外" —— 所以 `done` 事件
    要带 `compacted`，页面据此提示"完整数据见证据面板"。
    """

    def test_small_results_are_not_compacted(self):
        from api.assistant.ops.prompts import is_compacted
        from api.assistant.ops.tools import ToolResult

        result = ToolResult(name='get_system_health', ok=True, data={'counts': {'users': 3}})
        self.assertFalse(is_compacted([result]))

    def test_large_result_is_compacted(self):
        from api.assistant.ops.prompts import CONTEXT_ITEM_LIMIT, is_compacted
        from api.assistant.ops.tools import ToolResult

        data = {'sections': [{'detail': 'x' * 200} for _ in range(40)]}
        self.assertGreater(len(json.dumps(data, ensure_ascii=False)), CONTEXT_ITEM_LIMIT)
        self.assertTrue(is_compacted([ToolResult(name='get_system_health', ok=True, data=data)]))

    def test_failed_tool_error_is_measured_too(self):
        """失败工具的错误文本同样会进上下文，过长时也要标出来。"""
        from api.assistant.ops.prompts import is_compacted
        from api.assistant.ops.tools import ToolResult

        self.assertTrue(is_compacted([ToolResult(name='x', ok=False, error='e' * 4000)]))

    def test_done_event_carries_the_flag(self):
        from api.assistant.ops.orchestrator import _done

        self.assertTrue(_done({'compacted': True})['compacted'])
        self.assertFalse(_done({})['compacted'])
