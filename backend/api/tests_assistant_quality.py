"""助手质量指标的计算口径（第 594 批）

看板新增三个"回答质量结构"指标，算法都在这条链路上，所以直接用**构造行**测：
不塞真实消息、不跑模型，只验"哪些行进分母、哪些不算"。

最容易写错的是分母：
  · 降级文本（档案原文）没有 `【n】` 标记，不能算进"引用没被使用"；
  · 第 594 批之前的消息没有 `usage.retrieval`，不能算成"低分检索"。
"""
from django.test import TestCase

from api.views_assistant_admin import _quality_metrics


class _FakeAnswers:
    """最小可用的 queryset 替身：只需要 `.values(...)[:limit]`。"""

    def __init__(self, rows):
        self._rows = rows

    def values(self, *fields, **kwargs):  # noqa: ARG002 —— 只为兼容调用签名
        return _Sliced(self._rows)


class _Sliced:
    def __init__(self, rows):
        self._rows = rows

    def __getitem__(self, item):
        return self._rows[item]


class QualityMetricsTests(TestCase):
    def test_empty_queryset(self):
        result = _quality_metrics(_FakeAnswers([]))
        self.assertEqual(result['citation_used_rate'], 0.0)
        self.assertEqual(result['dosage_missing_rate'], 0.0)
        self.assertEqual(result['low_score_rate'], 0.0)
        self.assertEqual(result['diagnostic_rows'], 0)

    def test_citation_used_rate_ignores_rows_without_citations(self):
        rows = [
            {'citations': [{'n': 1}], 'usage': {'citation_marked': True}, 'degraded': False},
            {'citations': [{'n': 1}], 'usage': {}, 'degraded': False},
            # 降级文本：没有引用，不该进分母
            {'citations': [], 'usage': {}, 'degraded': True},
        ]
        result = _quality_metrics(_FakeAnswers(rows))
        self.assertEqual(result['citation_answers'], 2)
        self.assertEqual(result['citation_used'], 1)
        self.assertEqual(result['citation_used_rate'], 0.5)

    def test_dosage_missing_rate_only_counts_non_degraded(self):
        rows = [
            {'citations': [], 'usage': {'dosage_missing': ['interval']}, 'degraded': False},
            {'citations': [], 'usage': {}, 'degraded': False},
            # 降级文本不会触发用药校验（没有生成）
            {'citations': [], 'usage': {'dosage_missing': ['times']}, 'degraded': True},
        ]
        result = _quality_metrics(_FakeAnswers(rows))
        self.assertEqual(result['dosage_missing'], 1)
        self.assertEqual(result['dosage_missing_rate'], 0.5)

    def test_low_score_rate_uses_only_rows_with_diagnostics(self):
        rows = [
            {'citations': [], 'usage': {'retrieval': {'top_score': 104}}, 'degraded': False},
            {'citations': [], 'usage': {'retrieval': {'top_score': 4}}, 'degraded': False},
            # 第 594 批之前的消息没有诊断信息 → 不进分母
            {'citations': [], 'usage': {}, 'degraded': False},
        ]
        result = _quality_metrics(_FakeAnswers(rows))
        self.assertEqual(result['diagnostic_rows'], 2)
        self.assertEqual(result['low_score'], 1)
        self.assertEqual(result['low_score_rate'], 0.5)

    def test_usage_may_be_null(self):
        """历史消息的 usage 可能是 None / 空 dict，不能因此抛错。"""
        rows = [{'citations': None, 'usage': None, 'degraded': False}]
        result = _quality_metrics(_FakeAnswers(rows))
        self.assertEqual(result['citation_answers'], 0)
        self.assertEqual(result['diagnostic_rows'], 0)
