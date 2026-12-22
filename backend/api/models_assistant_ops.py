"""系统助手（管理端运维侧）的观测表。

## 为什么只有**一张**表，而且它不是"会话存储"

农户侧的 RAG 助手建了三张表（`models_assistant.py` 的 Session / Message / 引用 JSON），
因为那边要"会话列表 + 跨设备续聊 + 引用可点开"。运维侧三条都不成立：

  · 管理员只有一两个人，没有"会话列表"这种需求；
  · 上下文由前端持 `history`（最多 4 轮），服务端不需要读回来；
  · 引用是**工具返回值**，随答案一起返回即可，不需要按词条/文件去查"被引用过几次"。

所以这里的表只干一件事：**把这次问答的现场留下来**，好在事后回答
"最近系统助手的答案是不是变差了、哪一类意图答不上来"。这与 `AssistantMessage`
的 `degraded` / `latency_ms` / `usage` 是同一个用途，不是同一个对象。

## 为什么 `verified` 要单独一列

它与 `degraded` 是**两件不同的事**（与第 204 批把 `truncated` 从 `degraded` 里拆出来同理）：

  · `degraded=True` —— 没调模型，或调了但失败，答案是模板拼的；
  · `verified=False` —— 模型答了，但答案里的数字在工具返回值里找不到（可能编造）。

用户看到的都是"这答案不可信"，成因却完全不同：前者要查 provider，
后者要查提示词或工具返回。混成一列，排查时必然走错方向。

## 为什么不复用 `AssistantSession`

那个表带着 `pest` / `detection` / `consult_question` 三个字段，对运维会话恒为空；
而农户侧所有查询都要额外加 `scope` 过滤 —— 漏一处就会出现
"农户在自己的会话列表里看见管理员问的『数据库连不上怎么办』"。
这与第 193 批"不复用 `Conversation`（私信）"是同一条理由，不是洁癖。
"""
from __future__ import annotations

from django.conf import settings as django_settings
from django.db import models


class OpsAssistantTurn(models.Model):
    """系统助手的一次问答（一问一答一行）"""

    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='ops_assistant_turns', verbose_name='提问人',
    )
    question = models.TextField('问题')
    answer = models.TextField('答案', blank=True, default='')
    #: 组合意图写成 `health+howto`（与 `ops/intent.py` 的返回值一致）
    intent = models.CharField('意图', max_length=40, blank=True, default='')
    #: [{'name': 'get_system_health', 'ok': True, 'ms': 120, 'error': ''}]
    #: 只留"调了什么、成不成、多久"，**不留返回值** —— 返回值里有部署细节，
    #: 已经有脱敏后的答案与 evidence 可查，没必要再存一份原始数据。
    tool_calls = models.JSONField('工具调用', default=list, blank=True)
    degraded = models.BooleanField('是否降级', default=False)
    degrade_reason = models.CharField('降级原因', max_length=30, blank=True, default='')
    #: 答案里的数字是否**全部**能在工具返回值里找到（见 `ops/verify.py`）
    verified = models.BooleanField('数字已校验', default=True)
    latency_ms = models.PositiveIntegerField('耗时（毫秒）', default=0)
    usage = models.JSONField('token 用量', default=dict, blank=True)
    #: 第 645 批：从 usage 冗余出的整数字段，供 SQL 聚合与覆盖率统计使用；
    #: 避免 SQLite 上 JSON 聚合退化后只能扫描最近 500 条、以及数据量上涨后的性能问题。
    prompt_tokens = models.PositiveIntegerField('输入 token', default=0)
    completion_tokens = models.PositiveIntegerField('输出 token', default=0)
    model = models.CharField('实际使用的模型', max_length=60, blank=True, default='')
    #: 第 460 批：管理员的"有用 / 没用"判定（与农户侧 `AssistantMessage.verdict`
    #: 同一套取值，便于将来合并统计）。**只记判定，不回写答案**。
    verdict = models.CharField('有用性', max_length=10, blank=True, default='',
                               choices=(('helpful', '有用'), ('useless', '没用')))
    feedback_note = models.CharField('判定备注', max_length=200, blank=True, default='')
    feedback_at = models.DateTimeField('判定时间', null=True, blank=True)
    #: 第 636 批：入口来源（global_entry / feedback_row / alert_email / suggestion / typed …）。
    #: 只用于回答"哪个入口真的带来使用"；不参与任何权限/写操作判定。
    source = models.CharField('入口来源', max_length=32, blank=True, default='')
    created_at = models.DateTimeField('时间', auto_now_add=True)

    class Meta:
        verbose_name = '系统助手问答'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        indexes = [
            # 限流与"最近几天"都按时间倒序查
            models.Index(fields=['-created_at'], name='ops_turn_time_idx'),
            # 统计"哪类意图答不上来"要按 intent 分组
            models.Index(fields=['intent', '-created_at'], name='ops_turn_intent_idx'),
        ]

    def __str__(self):
        return f'{self.intent or "?"} · {(self.question or "")[:20]}'

    def save(self, *args, **kwargs):
        """第 645 批：写入时把 usage 里的 token 同步到整数列（两条口径保持一致）。

        `usage` 仍是唯一事实来源（保留 latency_ms / model_calls 等扩展字段）；
        整数列只做聚合冗余。调用方显式只更新其它字段（如 verdict）时，不会改动 token 列。
        """
        usage = self.usage if isinstance(self.usage, dict) else {}
        if 'prompt_tokens' in usage or 'completion_tokens' in usage:
            try:
                self.prompt_tokens = max(0, int(usage.get('prompt_tokens') or 0))
                self.completion_tokens = max(0, int(usage.get('completion_tokens') or 0))
            except (TypeError, ValueError):
                pass
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            fields = set(update_fields)
            if fields & {'usage', 'prompt_tokens', 'completion_tokens'}:
                fields.update({'prompt_tokens', 'completion_tokens'})
            kwargs['update_fields'] = list(fields)
        super().save(*args, **kwargs)


class OpsPendingWrite(models.Model):
    """一条**待确认的不可逆写**（第 425 批）。

    ## 为什么这件事必须落库，而不是留在 agent 的会话状态里

    确认要跨两次 HTTP 请求（提议一轮、确认一轮）。若把"待确认"存在进程内存或
    图编排的 checkpointer 里，gunicorn 起多个 worker 时会出现：**提议落在 A 进程，
    确认请求进了 B 进程** —— 表现是"点了确认没反应"，而且进程重启后静默丢失，
    没人知道曾经请求过一条删除。

    落库还多出两件内存方案给不了的东西：

      · 管理员能在 `AdminAuditLog` 旁边看见"有一条操作卡在待确认"（可查询、可排查）；
      · 事故复盘时能回答"谁在什么时候提议删了什么、谁确认的、执行了没有"。

    ## 一行只被消费一次

    `consume()` 用 `UPDATE ... WHERE status='pending'` 的**返回值**判断是否抢到，
    不写"先 SELECT 再 save"。双击、两个页签同时点、重放请求三种情况，
    只有前者能挡住重复执行 —— 而重复执行在不可逆操作上等于二次删除。

    ## 为什么记 `args` 快照而不是重新问模型

    执行阶段没有模型参与（确认环节不能交给模型，见
    内部设计稿（系统助手不可逆写，不随仓库分发）第五节）。执行只用这一行里的
    `action` + `args`，并且**再走一次 `actions.validate()`** 才落库 ——
    中间这段时间目标可能已被删掉、管理员可能已被降权。
    """

    STATUS = (
        ('pending', '待确认'),
        ('confirmed', '已确认'),
        ('cancelled', '已取消'),
        ('expired', '已过期'),
        ('failed', '执行失败'),
    )

    #: 凭据。**不可猜**（`uuid4().hex`），且是确认时的唯一依据 ——
    #: 不用"最近一条待确认"这种隐式指针，那会让两个管理员/两个页签互相串台。
    token = models.CharField('凭据', max_length=32, unique=True, db_index=True)
    #: `ops/actions.py` 的 `ACTIONS` 名字，执行前还要再核对一次白名单
    action = models.CharField('动作', max_length=64)
    #: `actions.validate()` 产出的**规范参数**（不是模型原始 arguments）
    args = models.JSONField('参数快照', default=dict)
    #: 人读目标："反馈 #12 番茄晚疫病"
    target = models.CharField('目标', max_length=200, blank=True, default='')
    #: 会改动的字段（提议时算好，执行时不再重算）
    changes = models.JSONField('会改动的字段', default=list, blank=True)
    status = models.CharField('状态', max_length=16, choices=STATUS,
                              default='pending', db_index=True)
    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='ops_pending_writes', verbose_name='提议人',
    )
    #: 提议时的管理员原话。确认时**重新校验要用它**："目标必须出自原话"这条不能跳
    question = models.TextField('提议时的原话', blank=True, default='')
    created_at = models.DateTimeField('提议时间', auto_now_add=True)
    #: 过期时间。过期后确认一律拒绝 —— 十分钟前的意图可能已经不是现在的意图
    expires_at = models.DateTimeField('过期时间', db_index=True)
    consumed_at = models.DateTimeField('消费时间', null=True, blank=True)

    class Meta:
        verbose_name = '系统助手待确认写操作'
        verbose_name_plural = verbose_name
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['user', 'status'], name='ops_pending_user_idx'),
            models.Index(fields=['status', 'expires_at'], name='ops_pending_exp_idx'),
        ]

    def __str__(self):
        return f'{self.action} · {self.target or "?"} · {self.status}'

    @property
    def is_open(self) -> bool:
        return self.status == 'pending'


class OpsActionUndo(models.Model):
    """可逆写的"撤销凭据"（第 477 批）。

    ## 为什么需要它

    助手能自动做三类**可逆**写（标已处理 / 确认或排除样本 / 写回复）。
    这些都是"改一个字段"，但**改错了没有退路** —— 只能人工去反馈页把状态改回去，
    而且改回去之后审计里只留下两条互不相干的操作，看不出"第二条是在撤销第一条"。

    所以在执行时就落一条撤销凭据：**改之前的字段值 + 10 分钟有效期**。
    撤销 = 按凭据把字段写回原值，并把凭据标记为已消费（一次性）。

    ## 三条边界

    1. **只对可逆写发凭据** —— 删除反馈是不可逆的，它走另一条路（`OpsPendingWrite` 二次确认）；
    2. **凭据一次性**：撤销成功即 `consumed_at` 落时间，重复点会得到"已经撤销过/已过期"，
       而不是把状态写成第三次的样子；
    3. **只留状态类字段**：`status` / `verify_status` / `admin_reply` / `handled_at` / `handled_by`。
       其中 `admin_reply` 是管理员自己写的文字（不是农户隐私），撤销必须能还原它。
    """

    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='ops_action_undos', verbose_name='执行人',
    )
    action = models.CharField('动作', max_length=64)
    target_type = models.CharField('目标类型', max_length=20, default='feedback')
    target_id = models.PositiveIntegerField('目标 id')
    target_repr = models.CharField('目标描述', max_length=200, blank=True, default='')
    #: 改之前的值：`{status, verify_status, admin_reply, handled_at, handled_by_id}`
    before_state = models.JSONField('改之前的字段值', default=dict)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    expires_at = models.DateTimeField('过期时间', db_index=True)
    consumed_at = models.DateTimeField('消费时间', null=True, blank=True)
    undone_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='ops_action_undos_done', verbose_name='撤销人',
    )

    class Meta:
        verbose_name = '系统助手撤销凭据'
        verbose_name_plural = '系统助手撤销凭据'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'consumed_at', 'expires_at'])]

    def __str__(self) -> str:
        return f'{self.action} #{self.target_id} @{self.created_at:%m-%d %H:%M}'

    @property
    def usable(self) -> bool:
        """还能不能撤销：没被消费、也没过期。"""
        from django.utils import timezone

        return self.consumed_at is None and self.expires_at > timezone.now()


class OpsAssistantLinkClick(models.Model):
    """第 635 批：回答后的"下一步"按钮点击（只用于观测，不影响权限/写操作）。

    为什么单独记：`links` 是第 634 批加的导流按钮 —— "有没有真被点、被点了多少"没有数据，
    就分不清"没人用"是答得不好、还是入口不明显。这里只记 `(turn, key)` 的**首次点击**：

      · `turn` 外键级联 —— 问答被清理时点击随之清理；
      · `(turn, key)` 唯一 —— 同一按钮重复点只算一次，点击率的分子是"点过下一步的问答数"；
      · `to` 只存站内 `/admin/` 路径（接口校验），是链接表里的固定目标，不含用户输入。
    """

    turn = models.ForeignKey(
        OpsAssistantTurn, on_delete=models.CASCADE, related_name='link_clicks',
        verbose_name='问答',
    )
    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='ops_link_clicks', verbose_name='点击人',
    )
    key = models.CharField('链接标识', max_length=40, blank=True, default='')
    to = models.CharField('目标路径', max_length=200, blank=True, default='')
    created_at = models.DateTimeField('点击时间', auto_now_add=True)

    class Meta:
        verbose_name = '系统助手下一步点击'
        verbose_name_plural = '系统助手下一步点击'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['turn', 'key'], name='uniq_ops_link_click_turn_key'),
        ]

    def __str__(self) -> str:
        return f'{self.key or "link"} @{self.turn_id}'
