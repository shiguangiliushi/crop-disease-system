"""会话级锚点与无锚点追问（第 598 批）

外部 review 指出线上 3 条 `no_source` 全是"这个病用什么药？"这类**首问无锚点**。
两个修法各自钉在测试里：

  1. **会话级锚点**：会话已绑定病害时，追问不再传 `pest_identifier` 也能命中；
     反过来，某条消息带了锚点，要**补绑**到会话上供后续复用。
  2. **无锚点追问**给专门话术（`no_anchor`），而不是笼统的"没匹配到"。
"""
from django.test import TestCase

from api.assistant import orchestrator, prompts
from api.assistant.orchestrator import _is_anchorless_followup
from api.models import PestInfo
from api.models_assistant import AssistantSession


class AnchorlessFollowupTests(TestCase):
    def setUp(self):
        # 判断"是否点名了病害"要查词条名，所以这里要先有词条
        PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
            symptoms='x', description='y',
        )

    def test_detects_deictic_question(self):
        self.assertTrue(_is_anchorless_followup('这个病用什么药？'))
        self.assertTrue(_is_anchorless_followup('它会不会传染'))

    def test_named_disease_is_not_anchorless(self):
        # 点了病名就不需要锚点：文本自己就能检索
        self.assertFalse(_is_anchorless_followup('番茄晚疫病用什么药'))
        self.assertFalse(_is_anchorless_followup('这个病，番茄晚疫病用什么药'))

    def test_plain_question_is_not_anchorless(self):
        self.assertFalse(_is_anchorless_followup('草莓怎么施肥'))
        self.assertFalse(_is_anchorless_followup(''))


class SessionAnchorTests(TestCase):
    """会话已绑定病害时，追问不传锚点也要能检索到。"""

    def setUp(self):
        self.user = self._make_user()
        self.pest = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
            symptoms='叶片水渍状暗绿斑，背面白色霉层', description='冷凉高湿流行',
        )

    def _make_user(self):
        from django.contrib.auth import get_user_model

        return get_user_model().objects.create_user(username='anchor_user', password='x')

    def test_session_pest_is_used_when_followup_has_no_identifier(self):
        session = AssistantSession.objects.create(
            user=self.user, title='识别结果追问', pest=self.pest,
        )
        prepared = orchestrator._prepare(
            user=self.user, question='用什么药', session=session,
            pest_identifier='', allow_llm=False,
        )
        # 命中锚点：排在第一的一定是会话绑定那条
        self.assertTrue(prepared.citations, '会话锚点没生效：追问没有命中任何词条')
        self.assertEqual(prepared.citations[0]['pest_id'], self.pest.pk)

    def test_identifier_binds_session_for_later_followups(self):
        session = AssistantSession.objects.create(user=self.user, title='新会话')
        orchestrator._prepare(
            user=self.user, question='这个病用什么药？', session=session,
            pest_identifier='tomato_late_blight', allow_llm=False,
        )
        session.refresh_from_db()
        self.assertEqual(session.pest_id, self.pest.pk, '首次带锚点的提问应把锚点绑到会话上')

    def test_anchorless_followup_gets_dedicated_reply(self):
        """没有锚点、也没有可检索文本时，走 `no_anchor` 而不是笼统的 `no_source`。"""
        session = AssistantSession.objects.create(user=self.user, title='空会话')
        prepared = orchestrator._prepare(
            user=self.user, question='这个病用什么药？', session=session,
            pest_identifier='', allow_llm=False,
        )
        self.assertEqual(prepared.early_reason, 'no_anchor')
        self.assertEqual(prepared.early_answer, prompts.degrade_text('no_anchor', 'zh'))

    def test_no_anchor_text_gives_actionable_steps(self):
        for lang, hints in (('zh', ('识别', '作物和病害名', '照片')), ('en', ('Detect', 'name the crop', 'photo'))):
            text = prompts.degrade_text('no_anchor', lang)
            for hint in hints:
                self.assertIn(hint, text, f'{lang} 的 no_anchor 缺少可执行步骤：{hint}')
