"""写操作失败原因细分（第 459 批）。

## 为什么

之前所有写失败都记成 `degraded=True / degrade_reason='action_failed'`：
"记录不存在""必须二次确认""权限不足""服务异常"在统计里长得一模一样，
排查时只能一条条翻正文。现在由 `ToolResult.code` 细分：

| `ToolResult.code` | 落库的 `degrade_reason` |
|---|---|
| `not_found` | `action_not_found` |
| `needs_confirm` | `action_needs_confirm` |
| `permission` | `action_permission` |
| 空 | `action_failed`（一般失败，保持原样） |

## 为什么放在 ToolResult 上

失败分类是**执行层**知道得最准的（它刚从数据库查过有没有这条记录），
编排层只做映射。放在 ToolResult 里，图执行路径（`run_read` / `prepare_write`）
也能一并带上，不用每个调用方自己猜。
"""
from django.contrib.auth import get_user_model
from django.test import TestCase

from .assistant.ops import actions, orchestrator, tools

User = get_user_model()


class FailureCodeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='fr_admin', password='pw123456', is_staff=True, is_superuser=True,
        )

    def test_tool_result_carries_code(self):
        result = tools.ToolResult(name='x', ok=False, error='e', code='not_found')
        self.assertEqual(result.code, 'not_found')
        self.assertEqual(result.as_dict()['code'], 'not_found')

    def test_missing_feedback_is_not_found(self):
        """校验与执行之间被删掉的记录 → `not_found`。

        注意：`actions.validate()` 会**前置查库**，所以"一开始就不存在"在
        校验阶段就被挡下了（走 `_refuse`，另一个用例覆盖）。这里构造的是
        "校验通过、执行前被删"的竞态 —— 那才是 `execute()` 真正会遇到的 not_found。
        """
        from .models import Feedback

        row = Feedback.objects.create(
            user=self.admin, category='suggestion', suggestion='占位',
        )
        validated = actions.validate('mark_feedback_handled',
                                   {'feedback_id': row.id, 'status': 'resolved'})[0]
        self.assertIsNotNone(validated, '记录存在时校验应通过')
        row.delete()            # 模拟并发删除
        result = actions.execute(validated, user=self.admin)
        self.assertFalse(result.ok)
        self.assertEqual(result.code, 'not_found')
        self.assertIn('不存在', result.error)

    def test_validation_refusal_is_classified(self):
        """校验阶段拦下的"不存在"也要分类（走 `_refuse`）。"""
        refused = orchestrator._refuse('mark_feedback_handled', '反馈 #999 不存在')
        self.assertEqual(refused.code, 'not_found')
        self.assertEqual(orchestrator._failure_reason(refused), 'action_not_found')

        disabled = orchestrator._refuse('delete_feedback', '该操作是不可逆操作，当前未开启')
        self.assertEqual(disabled.code, 'permission')

    def test_irreversible_without_confirm_is_needs_confirm(self):
        validated = actions.validate('delete_feedback', {
            'feedback_id': 1, 'confirm_username': self.admin.username,
        })[0]
        if validated is None:      # 功能开关关着时校验就拒绝，这里跳过
            self.skipTest('不可逆动作开关未开')
        result = actions.execute(validated, user=self.admin)
        self.assertFalse(result.ok)
        self.assertEqual(result.code, 'needs_confirm')

    def test_reason_mapping(self):
        self.assertEqual(orchestrator._failure_reason(tools.ToolResult(code='not_found')),
                         'action_not_found')
        self.assertEqual(orchestrator._failure_reason(tools.ToolResult(code='needs_confirm')),
                         'action_needs_confirm')
        self.assertEqual(orchestrator._failure_reason(tools.ToolResult(code='permission')),
                         'action_permission')
        # 没有 code 的失败保持原来的笼统值，避免已有统计断层
        self.assertEqual(orchestrator._failure_reason(tools.ToolResult()), 'action_failed')


class ModelThresholdToolTests(TestCase):
    """`get_model_thresholds` 工具（第 459 批）。

    它把"用的什么模型 / 多少类 / 阈值调过没有"接进助手 —— 此前这三件事
    只能去管理端页面看。数据各有唯一来源（`model_status()` + `thresholds()`），
    工具只做组合，不重新计算。
    """

    def setUp(self):
        from . import thresholds as threshold_module
        from .models_threshold import ModelThreshold

        threshold_module.invalidate()
        self.ModelThreshold = ModelThreshold
        self.threshold_module = threshold_module
        self.admin = User.objects.create_user(
            username='mt_admin', password='pw123456', is_staff=True, is_superuser=True,
        )

    def tearDown(self):
        self.threshold_module.invalidate()

    def test_tool_reports_model_and_defaults(self):
        from .assistant.ops import intent as ops_intent
        from .assistant.ops import tools as ops_tools

        result = ops_tools.get_model_thresholds()
        self.assertTrue(result.ok)
        self.assertEqual(result.data['model']['classes'], 39)
        self.assertGreaterEqual(result.data['default_threshold'], 0)
        self.assertEqual(result.data['custom_count'], 0)

        # 阈值关键词要能路由到这个工具
        self.assertIn('model', ops_intent.detect('模型有多少类，置信度阈值是多少'))

    def test_tool_lists_custom_overrides(self):
        from .assistant.ops import tools as ops_tools

        self.ModelThreshold.objects.create(
            identifier='Tomato___Late_blight', min_confidence=0.6, updated_by=self.admin,
        )
        self.threshold_module.invalidate()

        result = ops_tools.get_model_thresholds()
        self.assertEqual(result.data['custom_count'], 1)
        self.assertEqual(result.data['custom'][0]['identifier'], 'Tomato___Late_blight')
        self.assertAlmostEqual(result.data['custom'][0]['min_confidence'], 0.6)
