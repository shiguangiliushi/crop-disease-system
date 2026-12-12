"""助手回答的能力边界提示（第 612 批）

百科已标"这条模型能不能认出来"（第 610 批）。助手回答是另一条路径，
若不补一句，用户会以为"答得这么细，拍照也能认"。两种口径必须一致。

规则刻意克制：
  · 引用里**有一条能认** → 不提示（拿照片至少能命中那一条）；
  · **没有引用** → 不提示（`no_source`/`no_llm` 属于"没查到"，与"查到但不可识别"不同）。
"""
from django.test import TestCase

from api.assistant import capability, orchestrator, prompts
from api.model_capabilities import model_supported_identifiers
from api.models import PestInfo


class CapabilityNoticeTests(TestCase):
    def setUp(self):
        self.supported = PestInfo.objects.create(
            name='苹果黑星病', crop_type='苹果', english_identifier='apple_scab',
            name_en='Apple scab', symptoms='x', description='y')
        self.unsupported = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            name_en='Cucumber downy mildew', symptoms='x', description='y')
        model_supported_identifiers.cache_clear()

    def tearDown(self):
        model_supported_identifiers.cache_clear()

    def _cite(self, pest):
        return {'pest_id': pest.pk, 'name': pest.name}

    def test_appends_notice_for_uncovered_only(self):
        answer, names = capability.append_notice('用烯酰吗啉。', [self._cite(self.unsupported)])
        self.assertIn(prompts.capability_notice('zh'), answer)
        self.assertEqual(names, ['黄瓜霜霉病'])

    def test_no_notice_when_any_citation_is_covered(self):
        answer, names = capability.append_notice(
            '用烯酰吗啉。', [self._cite(self.unsupported), self._cite(self.supported)])
        self.assertEqual(answer, '用烯酰吗啉。')
        self.assertEqual(names, [])

    def test_no_notice_without_citations(self):
        answer, names = capability.append_notice('未收录。', [])
        self.assertEqual(answer, '未收录。')
        self.assertEqual(names, [])

    def test_notice_is_idempotent(self):
        first, _ = capability.append_notice('答案', [self._cite(self.unsupported)])
        second, _ = capability.append_notice(first, [self._cite(self.unsupported)])
        self.assertEqual(first, second, '重复追加会把提示写两遍')

    def test_english_notice(self):
        answer, _ = capability.append_notice('Use dimethomorph.', [self._cite(self.unsupported)], lang='en')
        self.assertIn(prompts.capability_notice('en'), answer)
        self.assertNotIn('本条回答', answer)

    def test_uncovered_names_deduped_in_citation_order(self):
        names = capability.uncovered_names([self._cite(self.unsupported), self._cite(self.unsupported)])
        self.assertEqual(names, ['黄瓜霜霉病'])


class OrchestratorWiringTests(TestCase):
    """两条生成路径（同步 / 流式）都要带这行提示，不能只改一条。"""

    def test_both_paths_call_capability_notice(self):
        import inspect

        source = inspect.getsource(orchestrator)
        # `ask()` 与 `ask_stream()` 各一次
        self.assertEqual(source.count('capability.append_notice('), 2,
                         '同步与流式必须都调用 capability.append_notice')
