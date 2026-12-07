"""用药字段代码侧校验 + 拒答引导的测试（第 593 批）

两条都直接关系用药安全，所以行为钉在测试里：

  · 词条里写了稀释倍数/安全间隔期，回答漏了 → 必须追加提醒；
  · 词条里本来没有该字段 → **不能**要求回答写（否则等于逼模型编数字）；
  · 拒答（`no_source`）必须给出可执行的下一步，而不只是"没匹配到"。
"""
from django.test import TestCase

from api.assistant import dosage, prompts


class DosageCheckTests(TestCase):
    KNOWLEDGE = (
        '番茄晚疫病：发病初期用霜脲·锰锌 600 倍液喷雾，安全间隔期 7 天，'
        '每季最多使用 3 次。'
    )

    def test_detects_all_missing_fields(self):
        answer = '建议及时用药，注意通风。'
        self.assertEqual(
            sorted(dosage.check_dosage(answer, self.KNOWLEDGE)),
            ['dilution', 'interval', 'times'],
        )

    def test_complete_answer_needs_no_notice(self):
        answer = ('发病初期用霜脲·锰锌 600 倍液喷雾，安全间隔期 7 天，'
                  '每季最多使用 3 次。')
        self.assertEqual(dosage.check_dosage(answer, self.KNOWLEDGE), [])

    def test_partial_answer_flags_only_missing(self):
        answer = '发病初期用霜脲·锰锌 600 倍液喷雾，注意轮换用药。'
        self.assertEqual(sorted(dosage.check_dosage(answer, self.KNOWLEDGE)), ['interval', 'times'])

    def test_knowledge_without_field_is_not_required(self):
        """词条没写安全间隔期时，不能要求回答写 —— 那是逼模型编数字。"""
        knowledge = '番茄晚疫病：及时通风降湿，清除病叶。'
        answer = '及时通风降湿，清除病叶。'
        self.assertEqual(dosage.check_dosage(answer, knowledge), [])

    def test_non_pesticide_knowledge_is_ignored(self):
        knowledge = '健康番茄管理：保持合理密植、及时浇水。'
        self.assertEqual(dosage.check_dosage('合理密植并浇水。', knowledge), [])

    def test_append_notice_adds_visible_line(self):
        text, missing = dosage.append_notice('建议及时用药。', self.KNOWLEDGE)
        self.assertIn('安全间隔期', text)
        self.assertIn('农药标签', text)
        self.assertIn('interval', missing)

    def test_append_notice_keeps_answer_when_complete(self):
        answer = '用霜脲·锰锌 600 倍液，安全间隔期 7 天，每季最多 3 次。'
        text, missing = dosage.append_notice(answer, self.KNOWLEDGE)
        self.assertEqual(text, answer)
        self.assertEqual(missing, [])

    def test_english_notice(self):
        text, _ = dosage.append_notice('Use fungicide.', self.KNOWLEDGE, lang='en')
        self.assertIn('product label', text)
        self.assertIn('pre-harvest interval', text)


class NoSourceGuidanceTests(TestCase):
    """拒答要有可执行的下一步（第 593 批）。"""

    def test_chinese_gives_actionable_hints(self):
        text = prompts.degrade_text('no_source', 'zh')
        for hint in ('作物名', '症状', '照片'):
            self.assertIn(hint, text, f'中文拒答缺少可执行提示：{hint}')

    def test_english_gives_actionable_hints(self):
        text = prompts.degrade_text('no_source', 'en')
        for hint in ('crop or disease name', 'symptom', 'photo'):
            self.assertIn(hint, text, f'英文拒答缺少可执行提示：{hint}')

    def test_unknown_language_falls_back_to_chinese(self):
        self.assertEqual(
            prompts.degrade_text('no_source', 'fr'),
            prompts.degrade_text('no_source', 'zh'),
        )

class ErrorTextTests(TestCase):
    """异常兜底话术不得透出厂商错误原文（第 595 批）。

    线上实测用户看到的是：`（AI 助手暂时不可用：HTTP 401：{"error": ...}）`
    —— 既看不懂，又把端点与错误结构暴露给用户。
    """

    def test_error_text_uses_friendly_hint(self):
        text = prompts.degrade_text('error_plain', 'zh', reason=prompts.error_hint('auth', 'zh'))
        self.assertIn('服务密钥配置有误', text)
        for leaked in ('HTTP 401', '{"error"', 'api key', 'traceback'):
            self.assertNotIn(leaked, text)

    def test_error_hint_covers_llm_kinds(self):
        """`llm.ERROR_KINDS` 里每一种都要有对应话术（否则回落到 other）。"""
        from api.assistant import llm

        for kind in llm.ERROR_KINDS:
            for lang in ('zh', 'en'):
                self.assertTrue(prompts.error_hint(kind, lang), f'{kind}/{lang} 缺少话术')
