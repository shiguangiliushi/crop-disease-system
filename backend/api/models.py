"""核心数据模型：用户、病害百科、识别历史、反馈、新闻、敏感词等。

⚠️ 文件**末尾**那批 `from . import models_xxx` 不能删：Django 只会自动加载 `api/models.py`，
卫星模块不被导入就不在 app registry 里，删用户时收集器漏掉它们的表，直到 COMMIT 才报外键失败。
"""
# 数据模型（用户 / 病害 / 防治方法 / 识别记录 / 反馈 / 新闻 / 敏感词…）
# ============================================================================
# 论坛相关模型在 `models_forum.py`（历史原因分开），多语言字段的 mixin 在
# `models_i18n.py`。
#
# 这个文件里最值得先读的是**两条生命周期**（都比字段定义重要）：
#   · **注销冷静期**（第 95 批加入、第 101 批改成 15 天）：
#     `request_deletion()` → `cancel_deletion()` → `soft_delete()`；
#     字段 `deletion_requested_at` / `deletion_scheduled_for` / `deletion_cancelled_at`。
#     语义见 `request_deletion` 的 docstring —— 申请后**立刻停用但保留个人信息**，
#     到期由 `manage.py purge_deletion_requests` 才真正清除；
#   · **敏感词**：改词库要 `cache.delete(...)` 让缓存失效（见模型里的说明）。
#
# ⚠️ 别在这里加"读的时候顺手写库"的逻辑：`serializers.py` 里已经有一处
# （`DetectionHistorySerializer.get_pest_info` 为修历史脏数据而回填），
# 那是例外，不是范式。
import logging  # 第 95 批：注销流程记日志
import uuid  # 第 95 批：注销时把密码置为不可用的随机串

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.conf import settings
from django.core.validators import FileExtensionValidator
from .storage_private import signed_media_storage  # 第 259 批：私有图自动签名

# 第 85 批：用户内容的英文译文元数据（反馈内容 / 管理员回复），见 models_i18n.py
from .models_i18n import TranslationMetaMixin

logger = logging.getLogger(__name__)


class CustomUser(AbstractUser):
    """
    Custom user model to include user roles and profile information.
    """
    ROLE_CHOICES = (
        ('ADMIN', 'System Administrator'),  # 系统管理员
        ('EDITOR', 'Information Editor'),  # 信息编辑员
        ('USER', 'Normal User'),  # 普通用户
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='USER', verbose_name="角色")  # 角色字段
    bio = models.TextField(blank=True, null=True, verbose_name="个人简介")  # 个人简介字段
    # 第 23 批新增：真实头像。
    # 此前模型里没有这个字段，而 UserProfileSerializer.get_avatar() 恒返回 None，
    # 前端只能靠 https://ui-avatars.com 这个**外网服务**生成占位图（断网即裂）。
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name="头像")

    # 第 35 批新增：登录失败锁定（防暴力破解）
    # 之前登录接口没有任何失败次数限制 —— 可以无限次猜密码（实测无验证码、无限流）。
    failed_login_attempts = models.PositiveSmallIntegerField('连续登录失败次数', default=0)
    locked_until = models.DateTimeField('锁定截止时间', null=True, blank=True)
    # 第 567 批：人工处置要留理由和期限。
    # `is_active=False` 只有布尔值，事后查不出"为什么停、到什么时候"，
    # 审计日志里也只有固定文案。到期自动恢复由 `restore_suspended` 命令 / 列表接口顺带执行。
    suspend_reason = models.TextField('停用原因', blank=True, default='')
    # 第 571 批：管理员私有备注与标签（只在管理端返回，农户端序列化器不含这些字段）。
    # 起因：排查一个账号"上次为什么被停"只能翻审计日志，翻完还得自己拼上下文。
    admin_note = models.TextField('管理员备注', blank=True, default='')
    #: 标签是字符串数组（SQLite/PG 都支持 JSONField）；比逗号分隔好处理，也不会出现
    #: "标签里本身带逗号"这种脏数据
    admin_tags = models.JSONField('管理员标签', default=list, blank=True)
    suspended_until = models.DateTimeField('停用到期时间（空 = 永久）', null=True, blank=True)

    # 第 42 批：等级与积分（等级由 points 推导，见 api/models_points.py）
    points = models.IntegerField('积分', default=0)

    # ========================================================================
    # 第 95 批：账号注销 / 删除（软删除）
    # ------------------------------------------------------------------------
    # 在此之前**没有注销账号的入口**：隐私政策里写着"如需注销账号请通过意见反馈提出申请"
    # （也就是靠人工），而管理端用户管理页明确只做读 —— 用户和管理员都删不了账号。
    #
    # 为什么是软删除而不是 `user.delete()`：
    #   · 帖子的 author 是 SET_NULL，评论/识别记录/积分流水是 CASCADE ——
    #     硬删会把它们一起带走。但这些是**社区共同内容**（别人的回复会变成孤儿），
    #     所以正确做法是"保留内容、清除个人信息"（见 soft_delete 的说明）。
    #   · 用户也可能后悔或需要申诉，留一条可追溯的记录比"查无此人"更负责。
    # ========================================================================
    # ========================================================================
    # 第 439 批：游客试用身份
    # ------------------------------------------------------------------------
    # 游客是**真用户**（有 token、能落识别历史与会话），所以不需要给识别/问答
    # 再写一套"匿名分支"—— 那会让同一条链路长出两个生产者。
    #
    # 为什么用字段而不是"用户名以 guest_ 开头"：
    #   前缀是**约定**，字段是**约束**。将来改命名规则、或者有人真注册了
    #   `guest_abc` 这种名字，靠字符串判断会静默错，而且是错在"统计里多算了一个人"
    #   这种很久之后才被发现的地方。
    #
    # 谁能建：只有 `POST /api/guest/session/`（见 api/guest.py），
    # 普通注册路径永远写 False。
    is_guest = models.BooleanField('游客试用账号', default=False, db_index=True)

    is_deleted = models.BooleanField('已注销', default=False, db_index=True)
    deleted_at = models.DateTimeField('注销时间', null=True, blank=True)
    deleted_by = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='deleted_users', verbose_name='注销操作人',
    )

    # ------------------------------------------------------------------------
    # 第 101 批：注销**冷静期**（申请 → 15 天内可取消 → 到期才真正删除）
    # ------------------------------------------------------------------------
    # 起因：第 95 批做成了"点一下立刻清空个人信息、不可撤销"。这在合规上没问题，
    # 但对用户不友好 —— 误点、情绪化操作、账号被盗后被恶意注销，都没有回头路。
    # 而且真要恢复只能找管理员手工改库（`username` 已经被改成 `deleted_<id>`，
    # 原用户名也未必还空着）。
    #
    # 现在的语义：
    #   · `deletion_requested_at` 有值、`is_deleted` 仍为 False → **冷静期**
    #     （账号已停用、无法登录，但个人信息完好，凭密码可取消）
    #   · 到期后由 `python manage.py purge_deletion_requests` 执行真正的软删除
    #     （`is_deleted=True` + 清个人信息）
    #
    # `deletion_scheduled_for` 单独存一列而不用"申请时间 + N 天"现算：
    # 冷静期长度将来可能调整，存量申请应当按**当时**的承诺执行，
    # 不能因为改了配置就提前/延后别人的注销日期。
    deletion_requested_at = models.DateTimeField('注销申请时间', null=True, blank=True, db_index=True)
    deletion_scheduled_for = models.DateTimeField('计划注销时间', null=True, blank=True, db_index=True)
    deletion_cancelled_at = models.DateTimeField('最近一次取消注销时间', null=True, blank=True)

    @property
    def is_locked(self):
        """当前是否处于锁定期"""
        return bool(self.locked_until and self.locked_until > timezone.now())

    @property
    def lock_remaining_seconds(self):
        """剩余锁定秒数（未锁定返回 0）"""
        if not self.is_locked:
            return 0
        return max(0, int((self.locked_until - timezone.now()).total_seconds()))

    def register_failed_login(self, max_attempts=5, lock_minutes=15):
        """
        记录一次登录失败；达到阈值就锁定账号。
        返回 (是否刚刚被锁定, 剩余尝试次数)
        """
        self.failed_login_attempts = (self.failed_login_attempts or 0) + 1
        just_locked = False

        if self.failed_login_attempts >= max_attempts:
            self.locked_until = timezone.now() + timezone.timedelta(minutes=lock_minutes)
            self.failed_login_attempts = 0  # 锁定后清零，解锁后重新计数
            just_locked = True

        self.save(update_fields=['failed_login_attempts', 'locked_until'])
        remaining = 0 if just_locked else max(0, max_attempts - self.failed_login_attempts)
        return just_locked, remaining

    def reset_login_failures(self):
        """登录成功后清零失败计数与锁定状态"""
        if self.failed_login_attempts or self.locked_until:
            self.failed_login_attempts = 0
            self.locked_until = None
            self.save(update_fields=['failed_login_attempts', 'locked_until'])

    # ------------------------------------------------------------------
    # 第 95 批：注销 / 删除账号
    # ------------------------------------------------------------------

    #: 注销后对外显示的名字。刻意**不含 id**：带上 id 就等于换个写法继续暴露身份。
    DELETED_DISPLAY_NAME = '已注销用户'
    DELETED_DISPLAY_NAME_EN = 'Deactivated user'

    @property
    def display_name(self):
        """对外展示名（注销后不再泄露原用户名）"""
        return self.DELETED_DISPLAY_NAME if self.is_deleted else self.username

    # ------------------------------------------------------------------
    # 第 101 批：注销冷静期（申请 / 取消 / 到期）
    # ------------------------------------------------------------------
    # 起因：第 95 批做成了"点一下立刻清空个人信息、不可撤销"。合规上没问题，
    # 但对用户不友好 —— 误点、情绪化操作、账号被盗后被恶意注销，都没有回头路；
    # 想恢复只能找管理员手工改库（`username` 已改成 `deleted_<id>`，
    # 原用户名也未必还空着）。
    #
    # 现在的语义：
    #   · `deletion_requested_at` 有值且 `is_deleted=False` → **冷静期**
    #     （账号已停用、无法登录；个人信息完好，凭密码可取消）
    #   · 到期后由 `manage.py purge_deletion_requests` 执行真正的软删除
    #   · 管理员删除走 `request_deletion(immediate=True)` —— 不进冷静期

    @staticmethod
    def deletion_grace_days():
        """冷静期天数（默认 15，可用 DJANGO_ACCOUNT_DELETION_GRACE_DAYS 覆盖）"""
        try:
            return max(0, int(getattr(settings, 'ACCOUNT_DELETION_GRACE_DAYS', 15)))
        except (TypeError, ValueError):
            return 15

    @property
    def has_pending_deletion(self):
        """是否处于冷静期（已申请注销、未到期、未取消）"""
        return bool(
            not self.is_deleted
            and self.deletion_requested_at
            and self.deletion_scheduled_for
        )

    @property
    def deletion_days_left(self):
        """冷静期还剩几天（向上取整）；没有待处理申请时返回 0"""
        if not self.has_pending_deletion:
            return 0
        remaining = (self.deletion_scheduled_for - timezone.now()).total_seconds()
        if remaining <= 0:
            return 0
        return int(-(-remaining // 86400))  # 向上取整，避免显示"还剩 0 天"

    def request_deletion(self, *, by=None, reason='', immediate=False):
        """
        申请注销。默认进入**冷静期**；`immediate=True` 直接执行（管理员删除用）。

        冷静期内做的事：
          · `is_active=False` —— **立即无法登录**（用户申请注销时最直接的预期）
          · 记录申请时间与计划删除时间（单独存一列，见字段注释的说明）
          · 失效所有 API Token 与已登录会话（否则"注销了但另一台设备还在用"）

        冷静期内**刻意不做**的事：不清个人信息、不改用户名、不改密码 ——
        因为要允许用户凭密码取消。真正清空发生在冷静期结束后的 `soft_delete`。

        返回 `(计划删除时间, 被清理的头像名)`；immediate=True 时第一项为 None。
        """
        if immediate:
            return None, self.soft_delete(by=by, reason=reason)

        now = timezone.now()
        self.is_active = False
        self.deletion_requested_at = now
        self.deletion_scheduled_for = now + timezone.timedelta(days=self.deletion_grace_days())
        self.deletion_cancelled_at = None
        self.failed_login_attempts = 0
        self.locked_until = None
        self.save(update_fields=[
            'is_active', 'deletion_requested_at', 'deletion_scheduled_for',
            'deletion_cancelled_at', 'failed_login_attempts', 'locked_until',
        ])

        # 凭证一起失效：申请注销后不该再有设备能用这张账号
        # 第 231 批：两种 token 一起吊销（见 models_token.revoke_all）
        from .models_token import revoke_all
        revoke_all(self)
        self._clear_sessions()

        logger.info('账号进入注销冷静期: id=%s 计划删除=%s', self.id, self.deletion_scheduled_for)
        return self.deletion_scheduled_for, ''

    def cancel_deletion(self):
        """取消注销申请（冷静期内有效）：恢复可用并清掉申请标记"""
        if not self.has_pending_deletion:
            return False
        self.is_active = True
        self.deletion_cancelled_at = timezone.now()
        self.deletion_requested_at = None
        self.deletion_scheduled_for = None
        self.save(update_fields=[
            'is_active', 'deletion_cancelled_at',
            'deletion_requested_at', 'deletion_scheduled_for',
        ])
        logger.info('账号取消注销: id=%s', self.id)
        return True

    def _clear_sessions(self):
        """清掉 Django 会话里属于本用户的记录（管理员被删后会话仍可用是实测过的漏洞）"""
        from django.contrib.sessions.models import Session
        try:
            for session in Session.objects.filter(expire_date__gte=timezone.now()):
                try:
                    data = session.get_decoded()
                except Exception:  # noqa: BLE001
                    # 会话数据在缓存里；缓存过期而数据库行还在时 get_decoded() 会抛异常
                    # （Django 自己也会打 "Session data corrupted" 警告）。跳过即可。
                    continue
                if str(data.get('_auth_user_id')) == str(self.id):
                    session.delete()
        except Exception as exc:  # noqa: BLE001
            logger.warning('清理用户 %s 的会话失败: %s', self.id, exc)

    def soft_delete(self, *, by=None, reason=''):
        """
        **软删除账号**：清除个人信息、禁止登录、失效全部凭证，但保留数据行。

        具体做的事：
          1. 清掉个人标识：用户名改成 `deleted_<id>`、邮箱/姓名/简介/头像全部清空；
             （用户名必须让出来并变形，否则"已注销"的用户名还能被人拿去试探身份）
          2. `is_active=False` + `is_deleted=True` + 记时间与操作人；
          3. 删掉 API Token、把密码换成一段不可用的随机串
             （即使有人拿到旧 token 或旧密码也无法再用这张账号）；
          4. 清掉 Django 会话里属于他的记录（否则管理员被删后，**已经登录的 admin 会话
             仍然能用** —— 这是实测过的真实漏洞）。

        第 101 批：这个方法现在承担两个入口 ——
          · 冷静期到期后的**执行**（`purge_deletion_requests` 调用）；
          · 管理员直接删除（`request_deletion(immediate=True)`）。
        两者都要求"这一步之后不可恢复"，所以共用这里。

        第 522 批：**识别记录与识别图片一并删除**。
        原因：隐私政策承诺"注销后清除个人信息"，而识别图片是可以还原用户行为的
        个人数据；此前只清账号字段、图片仍留在 media 目录 —— 文案与实现不符，
        属于《个人信息保护法》意义上的"删除不彻底"。现在冷静期到期后真正删掉。

        刻意**不删**的东西：
          · 帖子（`author` 是 SET_NULL，硬删会连带把别人的评论一起带走）；
          · 评论、积分流水的**行**仍在（社区内容，展示为"已注销用户"）；
          · 管理审计日志（法定留痕，且已不含个人信息明文）。

        返回被清理的头像名（调用方可据此删文件），没有则返回空串。
        """
        old_avatar = self.avatar.name if self.avatar else ''

        # 1) 让出用户名并清除个人信息
        self.username = f'deleted_{self.id}'
        self.email = ''
        self.first_name = ''
        self.last_name = ''
        self.bio = ''
        self.avatar = None
        # 2) 标记
        self.is_active = False
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by = by
        self.failed_login_attempts = 0
        self.locked_until = None
        # 3) 密码置为不可用（随机串，没人知道；不是空串 —— 空串在某些后端等于"无密码可校验"）
        self.set_password(uuid.uuid4().hex + uuid.uuid4().hex)

        self.save(update_fields=[
            'username', 'email', 'first_name', 'last_name', 'bio', 'avatar',
            'is_active', 'is_deleted', 'deleted_at', 'deleted_by',
            'deletion_requested_at', 'deletion_scheduled_for',
            'failed_login_attempts', 'locked_until', 'password',
        ])

        # 4) 删除识别记录与其图片（第 522 批）
        #    只删"这一次注销的人"的记录；图片文件先取路径再删行，避免删了行找不到文件。
        from .models import DetectionHistory as _DH
        for record in _DH.objects.filter(user=self):
            for field in ('image', 'annotated_image', 'label_image'):
                f = getattr(record, field, None)
                if f:
                    try:
                        f.delete(save=False)
                    except Exception:  # noqa: BLE001 - 文件丢失不该阻塞注销
                        pass
            record.delete()

        # 5) 失效 API Token（第 231 批：含每设备一张的 DeviceToken）
        from .models_token import revoke_all
        revoke_all(self)

        # 5) 清会话（关键：不做这一步，已登录的 admin 会话还能继续操作）
        #    第 101 批：这段逻辑与 request_deletion 共用 `_clear_sessions()`
        self._clear_sessions()

        logger.info(
            '账号已注销: id=%s（操作人=%s 原因=%s）',
            self.id, getattr(by, 'id', None) or 'self', reason or '-',
        )
        return old_avatar

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = verbose_name


class EditorModuleGrant(models.Model):
    """
    信息编辑员（role=EDITOR）的**模块授权**（第 128 批）
    ============================================================================
    背景：第 125 批给 `role='EDITOR'` 接上了一个笼统的 `CONTENT` 能力 ——
    拿到它就能维护病害百科、新闻、内容审核、意见反馈**全部四块**。
    用户要求"分成内容审核 / 新闻管理 / 病害百科 / 意见反馈，功能互不干扰"，
    于是把"内容"这一个能力拆成四个**模块**，按人授权：

        · 只勾「新闻管理」的编辑员，进后台只看到新闻管理；
        · 他去打开病害百科维护会被告知没有该模块权限（后端 403，不是靠前端藏菜单）。

    为什么用**独立模型**而不是 CustomUser 上的一个 JSON/逗号串字段：
      1. 可以直接查"谁是新闻编辑" —— 待审通知、公告这类"该通知谁"的逻辑要用
         （`is_staff=True` 那种粗筛法会把不该收到的人也算进去）；
      2. `unique_together` 保证同一人同一模块不会重复授权；
      3. Django admin 里能直接看/改（运维排障时不用猜字段格式）。
    代价是多一次 JOIN —— 但这一层只在"每个请求判定一次权限"时用，可以忽略
    （`has_content_module()` 会带上 select_related / 一次 values_list 查询）。

    ⚠️ 这张表只对 `role='EDITOR'` 有意义：全权管理员（is_staff / is_superuser /
    role=ADMIN）四个模块**全都有**，不查这张表；普通用户查了也不会通过。
    """

    MODULE_CHOICES = (
        ('review', '内容审核'),      # 审核队列 / 举报处置 / 敏感词
    ('forum', '论坛交流'),       # 第 151 批：帖子与评论的管理（含置顶加精、帖子审核）
        ('news', '新闻管理'),        # 行业动态的增删改与上下架
        ('pests', '病害百科'),       # 病害词条 + 批量导入 + 农事任务
        ('feedback', '意见反馈'),    # 反馈查看与回复
    )

    user = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE, related_name='editor_modules',
        verbose_name='编辑员',
    )
    module = models.CharField('模块', max_length=20, choices=MODULE_CHOICES)
    granted_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='granted_editor_modules', verbose_name='授权人',
    )
    created_at = models.DateTimeField('授权时间', auto_now_add=True)

    class Meta:
        verbose_name = '编辑员模块授权'
        verbose_name_plural = verbose_name
        unique_together = ('user', 'module')
        ordering = ('user_id', 'module')

    def __str__(self):
        return f'{self.user_id}:{self.module}'


class SensitiveWord(models.Model):
    """
    敏感词（第 38 批）

    管理员维护；发帖/评论/反馈/新闻都会先过一遍（见 `api/sensitive.py`）。
    放在这里而不是单独模块，是因为 Django 只在 app 的 models 模块里自动发现模型。
    """

    CATEGORY_CHOICES = (
        ('ad', '广告推广'),
        ('abuse', '辱骂攻击'),
        ('politics', '涉政违规'),
        ('other', '其它'),
    )

    word = models.CharField('敏感词', max_length=50, unique=True)
    #: 英文对照（第 135 批）。**只用于显示**，不参与匹配：
    #: 词条本身是"被拦截的字面串"，中文词库在英文界面下就是一串中文，
    #: 英文管理员看不出拦的是什么 —— 所以给每条一个英文说法。
    #: ⚠️ 想拦英文垃圾词请**新增一条词条**（word 填英文），不要把英文写进这里：
    #: 匹配只看 `word`（见 api/sensitive.py），写这里不会生效，反而会让人以为拦住了。
    word_en = models.CharField('英文对照', max_length=80, blank=True, default='')
    category = models.CharField('分类', max_length=20, choices=CATEGORY_CHOICES, default='other')
    is_active = models.BooleanField('启用', default=True)
    note = models.CharField('备注', max_length=200, blank=True, default='')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '敏感词'
        verbose_name_plural = verbose_name
        ordering = ['category', 'word']

    def __str__(self):
        return self.word

    def save(self, *args, **kwargs):
        from django.core.cache import cache
        self.word = (self.word or '').strip()
        super().save(*args, **kwargs)
        cache.delete('sensitive_words:active')  # 词库变了立即失效

    def delete(self, *args, **kwargs):
        from django.core.cache import cache
        result = super().delete(*args, **kwargs)
        cache.delete('sensitive_words:active')
        return result


class CropVariety(models.Model):
    """
    Crop variety management.
    """
    name = models.CharField(max_length=100, verbose_name="作物品种名称")  # 品种名称字段
    description = models.TextField(blank=True, null=True, verbose_name="描述")  # 品种描述字段

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "作物品种"
        verbose_name_plural = verbose_name


class PestInfo(models.Model):
    """
    Pest and disease information management.
    """
    name = models.CharField(max_length=255, verbose_name="病害名称")  # 病害名称字段
    # 第 69 批（多语言 C 阶段）：内容数据英文字段。
    # 说明：这些是**数据**（病害名/作物名来自 PlantVillage 数据集），界面文案的翻译不应塞进前端文案表，
    # 所以给数据加 *_en 字段；前端按当前语言选择显示哪个字段，后端管理界面可人工校正。
    name_en = models.CharField(max_length=255, blank=True, default='', verbose_name="病害名称（英文）")
    image = models.ImageField(upload_to='pest_images/', blank=True, null=True, verbose_name="病害图片")  # 病害图片字段
    crop_type = models.CharField(max_length=100, verbose_name="作物类型")  # 作物类型字段
    crop_type_en = models.CharField(max_length=100, blank=True, default='', verbose_name="作物类型（英文）")
    symptoms = models.TextField(verbose_name="症状", default="暂无症状描述")  # 症状描述字段
    # 第 72 批：症状/发病规律也补英文字段 —— 此前只有 name/crop_type 有英文，
    # 于是英文界面下"症状 / 发病规律"整段仍是中文（用户反馈"切换成英语还是没有完全翻译"）。
    symptoms_en = models.TextField(blank=True, default='', verbose_name="症状（英文）")
    english_identifier = models.CharField(max_length=255, unique=True, verbose_name="英文标识符")  # 英文标识符字段

    description = models.TextField(verbose_name="详细描述", default="暂无详细描述")  # 详细描述字段
    description_en = models.TextField(blank=True, default='', verbose_name="详细描述（英文）")

    # 第 192 批（K2）：校准版知识库带来的两个新字段。
    scientific_name = models.TextField(blank=True, default='', verbose_name="拉丁学名")
    # sources 是**来源 URL 列表**（校准版每条附 3~4 条权威来源）——助手回答要能引用它，
    # 所以用 JSONField 存数组而不是拼接成一个 TextField：拼接后前端无法逐条渲染成可点链接。
    sources = models.JSONField(default=list, blank=True, verbose_name="数据来源（URL 列表）")

    # 第 243 批：**知识时效性**。化学防治里带农药登记信息，文档自己定了"每 1~2 年复核"，
    # 但此前没有任何字段能回答"这条多久没复核了" —— 管理端无法发现过期知识。
    # 语义是"最近一次人工复核（确认仍然有效）"的时间，不是"最后编辑时间"：
    # 只改了错别字不算复核，所以不用 auto_now 自动刷新。
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="最近复核时间")

    def __str__(self):
        return f"{self.crop_type} - {self.name}"

    class Meta:
        verbose_name = "病害信息"
        verbose_name_plural = verbose_name
        unique_together = ('name', 'crop_type')


class CropHealthProfile(models.Model):
    """
    作物健康管理档案（第 192 批新增）—— 落校准版知识库里的 12 条 `healthy` 记录。

    为什么**不**塞进已有的两张表（这是 K2 唯一需要决策的地方）：
      · `PestInfo` 是**病害**表：它的词条由识别结果反查（`pest_lookup`），把"健康栽培"
        内容并进去会让"识别用词条"与"栽培管理档案"互相污染；
      · `CropVariety` 是**品种**表（`name` + `description`），语义是"某个品种怎么样"，
        而这里是"某个作物的健康形态与五类管理"，完全不是一回事。

    与 `PestInfo` 的关系：库里已有 12 条 `*_healthy` 词条（如「健康番茄」），
    那是**识别用**的；本表是**栽培管理用**的，用 `pest` 外键把两者接起来，
    不合并 —— 这样"识别命中健康叶片的用户"也能被引导到对应作物的管理建议。
    """

    #: healthy 记录的 7 个维度 → 字段名。迁移/导入/翻译都按这张表走。
    DIMENSION_FIELDS = {
        '健康形态特征': 'morphology',
        '健康生长条件': 'growing_conditions',
        '农业健康管理': 'care_agricultural',
        '化学保护': 'care_chemical',
        '生态健康管理': 'care_ecological',
        '物理保护': 'care_physical',
        '健康监测': 'care_monitoring',
    }

    pest = models.OneToOneField(
        PestInfo, null=True, blank=True, on_delete=models.SET_NULL, related_name='health_profile',
        verbose_name="对应词条",  # 指向 12 条 *_healthy 词条之一
    )
    crop_type = models.CharField(max_length=100, db_index=True, verbose_name="作物类型")
    name = models.CharField(max_length=255, verbose_name="档案名称")  # 如「健康番茄」
    crop_type_en = models.CharField(max_length=100, blank=True, default='', verbose_name="作物类型（英文）")
    name_en = models.CharField(max_length=255, blank=True, default='', verbose_name="档案名称（英文）")
    scientific_name = models.TextField(blank=True, default='', verbose_name="拉丁学名")

    morphology = models.TextField(blank=True, default='', verbose_name="健康形态特征")
    morphology_en = models.TextField(blank=True, default='', verbose_name="健康形态特征（英文）")
    growing_conditions = models.TextField(blank=True, default='', verbose_name="健康生长条件")
    growing_conditions_en = models.TextField(blank=True, default='', verbose_name="健康生长条件（英文）")

    care_agricultural = models.TextField(blank=True, default='', verbose_name="农业健康管理")
    care_agricultural_en = models.TextField(blank=True, default='', verbose_name="农业健康管理（英文）")
    care_chemical = models.TextField(blank=True, default='', verbose_name="化学保护")
    care_chemical_en = models.TextField(blank=True, default='', verbose_name="化学保护（英文）")
    care_ecological = models.TextField(blank=True, default='', verbose_name="生态健康管理")
    care_ecological_en = models.TextField(blank=True, default='', verbose_name="生态健康管理（英文）")
    care_physical = models.TextField(blank=True, default='', verbose_name="物理保护")
    care_physical_en = models.TextField(blank=True, default='', verbose_name="物理保护（英文）")
    care_monitoring = models.TextField(blank=True, default='', verbose_name="健康监测")
    care_monitoring_en = models.TextField(blank=True, default='', verbose_name="健康监测（英文）")

    sources = models.JSONField(default=list, blank=True, verbose_name="数据来源（URL 列表）")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "作物健康管理"
        verbose_name_plural = verbose_name


class PreventionMethod(models.Model):
    CATEGORY_CHOICES = [
        ('AGRICULTURAL', '农业防治'),  # 农业防治
        ('CHEMICAL', '化学防治'),  # 化学防治
        ('ECOLOGICAL', '生态防治'),  # 生态防治
        ('PHYSICAL', '物理防治'),  # 物理防治
        ('MONITORING', '监测预警'),  # 监测预警
    ]
    pest = models.ForeignKey(PestInfo, related_name='prevention_methods', on_delete=models.CASCADE,
                             verbose_name="关联病害")
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, verbose_name="防治类别")  # 防治类别字段
    measure = models.TextField(verbose_name="具体措施")  # 具体措施字段
    # 第 72 批：防治措施也补英文字段（英文界面下防治建议此前整段是中文）
    measure_en = models.TextField(blank=True, default='', verbose_name="具体措施（英文）")

    def __str__(self):
        return f"{self.pest.name} - {self.get_category_display()}"

    class Meta:
        verbose_name = "防治方法"
        verbose_name_plural = verbose_name


class DetectionHistoryQuerySet(models.QuerySet):
    """识别记录的默认查询集（第 439 批新增 `real_users()`）。"""

    def real_users(self):
        """只留真实用户（排除游客试用账号）。

        ⚠️ 用在**统计与列表**上（看板 / 系统健康 / 预警热度 / 农事日历 / 管理端识别列表）。
        **不要**用在"看某人自己的历史"上：那里的条件本来就是 `filter(user=request.user)`，
        游客看自己的记录是正常的 —— 再套一层只会让游客的历史页变成空白，
        看起来像 bug（而它其实是权限问题）。
        """
        return self.exclude(user__is_guest=True)


class DetectionHistory(models.Model):
    """单条识别记录（识别历史列表的数据源）。

    ⚠️ `pest_info` 允许为 NULL —— 老数据、或识别结果没匹配到词条时就是空的，
    读的地方不能假设它一定存在（序列化器里那段回填正是为此）。
    """
    objects = DetectionHistoryQuerySet.as_manager()

    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, verbose_name="用户")
    image = models.ImageField(upload_to='detection_history/',
                              storage=signed_media_storage,  # 第 259 批：.url 自动带签名
                              verbose_name="检测图片")  # 检测图片字段
    annotated_image = models.ImageField(upload_to='detection_history/annotated/', blank=True, null=True,
                                       storage=signed_media_storage,  # 第 259 批：.url 自动带签名
                                        verbose_name="标注图片")  # 标注图片字段
    detection_result = models.CharField(max_length=255, verbose_name="检测结果")
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name="检测时间")
    pest_info = models.ForeignKey(PestInfo, on_delete=models.SET_NULL, null=True, blank=True,
                                  verbose_name="关联病害")
    confidence = models.FloatField(null=True, blank=True, verbose_name="置信度")
    # 第 528 批：这条记录是哪一版权重判的。
    # 老记录留空（无法追溯历史），新记录在识别时就写入当时的 active 版本；
    # SET_NULL：删版本登记不该连带删识别记录（历史是事实）。
    model_version = models.ForeignKey(
        'api.ModelVersion', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='detections', verbose_name='识别模型版本',
    )
    # 第 535 批：两段式识别的逐叶结果（每项含 bbox / 病害 / 置信度）。
    # 空列表 = 这次走的是老路径（整图单结论）。
    leaves = models.JSONField('逐叶结果', default=list, blank=True)

    def __str__(self):
        return f"{self.user.username} - {self.detection_result} at {self.timestamp}"

    class Meta:
        verbose_name = "识别历史"
        verbose_name_plural = verbose_name
        ordering = ['-timestamp']  # 默认按时间倒序排列
        # 第 286 批：历史列表 = "user + 时间倒序"；管理端统计按检测结果聚合。
        indexes = [
            models.Index(fields=['user', '-timestamp'], name='dh_user_ts_idx'),
            models.Index(fields=['timestamp'], name='dh_ts_idx'),
            models.Index(fields=['detection_result'], name='dh_result_idx'),
        ]


# 用户反馈模型
class Feedback(TranslationMetaMixin):
    """
    用户反馈

    第 26 批（用户协议/隐私政策/帮助中心/意见反馈四块一起补）扩展：
    - 原来只能承载"识别结果对不对"这种反馈（`disease_name` / `is_correct` 都是必填），
      没法用来提交一般性的意见与问题；
    - 现把这两个字段改为可选，并补上「反馈类型 / 处理状态 / 管理员回复 / 处理时间」，
      于是既能继续服务识别结果反馈，也能支撑独立的「意见反馈」页面。

    第 85 批：补英文译文字段。
    反馈内容与管理员回复都是**人写的中文**（用户写的意见、管理员写的答复），
    英文界面下原来是中文。这里沿用论坛那套"译文 + 指纹 + 来源"的机制
    （见 models_i18n.py），译文由 `manage.py translate_forum_content --kind=feedback`
    或管理员在 Django admin 里手工填写。
    """
    CATEGORY_CHOICES = (
        ('suggestion', '功能建议'),
        ('bug', '问题反馈'),
        ('recognition', '识别纠错'),  # 由「病害识别」结果页的"识别正确/不正确"产生
        ('other', '其他'),
    )
    STATUS_CHOICES = (
        ('pending', '待处理'),
        ('processing', '处理中'),
        ('resolved', '已处理'),
    )

    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, verbose_name="用户", null=True, blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='suggestion',
                               verbose_name="反馈类型")  # 反馈类型（意见反馈页使用）
    image = models.ImageField(upload_to='feedback_images/', storage=signed_media_storage,
                              verbose_name="反馈图片", null=True, blank=True)  # 反馈图片字段
    disease_name = models.CharField(max_length=255, blank=True, default='',
                                   verbose_name="病害名称")  # 病害名称字段（识别结果反馈才有）
    confidence = models.FloatField(null=True, blank=True, verbose_name="置信度")
    is_correct = models.BooleanField(null=True, blank=True, verbose_name="识别是否正确")  # 识别是否正确字段（识别结果反馈才有）
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name="反馈时间")  # 反馈时间字段
    suggestion = models.TextField(blank=True, null=True, verbose_name="反馈内容")  # 反馈内容（原"用户建议"）
    #: ⚠️ 第 225 批（P2-7）：**联系方式（选填）**。
    #: 改前反馈表单没有任何联系途径 —— 管理员看到"上传后没反应"这种描述时，
    #: 想追问"哪个浏览器、哪张图、什么时间"完全找不到人，只能放弃或猜。
    #: 一个自由字段就够：用户实际只会填一种（电话 / 微信 / 邮箱），
    #: 拆成三个字段会得到两组空列，筛选也无从下手。
    contact = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name="联系方式（选填）",
        help_text="电话 / 微信 / 邮箱均可，便于管理员追问细节",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending',
                              verbose_name="处理状态")  # 处理状态（管理员在后台流转）
    admin_reply = models.TextField(blank=True, default='', verbose_name="管理员回复")  # 管理员回复
    handled_at = models.DateTimeField(null=True, blank=True, verbose_name="处理时间")

    # 第 85 批：英文译文（反馈内容 + 管理员回复各一份）
    suggestion_en = models.TextField(blank=True, default='', verbose_name="反馈内容（英文）")
    admin_reply_en = models.TextField(blank=True, default='', verbose_name="管理员回复（英文）")

    # ========================================================================
    # 第 91 批：把"识别纠错"变成**可用的训练样本**
    # ------------------------------------------------------------------------
    # 改前的断链（很典型）：前端 `DetectView.vue` 提交反馈时**一直在传**
    # `detection_id`（移动端 `api/detection.js` 同样传），但 Feedback 模型与
    # 序列化器都没有这个字段 —— 参数被静默丢弃。结果是：
    #   · 反馈无法回指那条识别记录（管理员在后台复查不了原图与置信度）；
    #   · 纠错只存了"对/错"，没有"正确是哪一种" → 负反馈只能计数，**变不成标签**；
    #   · 没有任何导出入口，人工确认过的样本只能靠手抄。
    # 补上下面四个字段后，链路就闭合了：识别 → 纠错（含正确类别）→ 审核确认 → 导出数据集。
    # ========================================================================
    detection = models.ForeignKey(
        'DetectionHistory', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='feedbacks', verbose_name="关联识别记录",
    )
    corrected_pest = models.ForeignKey(
        PestInfo, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='corrections', verbose_name="纠正为（正确病害）",
    )
    VERIFY_CHOICES = (
        ('pending', '待确认'),    # 用户提交后默认状态：还没人核对
        ('confirmed', '已确认'),  # 管理员核对过，可以进训练集
        ('rejected', '已排除'),   # 明显误报/无效，不进训练集
    )
    verify_status = models.CharField(
        max_length=10, choices=VERIFY_CHOICES, default='pending',
        verbose_name="样本确认状态",
    )
    exported_at = models.DateTimeField(
        null=True, blank=True, verbose_name="上次导出时间",
    )

    def __str__(self):
        return f"{self.disease_name} - {'正确' if self.is_correct else '不正确'}"

    @property
    def is_trainable(self):
        """
        这条反馈能不能当训练样本用

        需要同时满足：分类是识别纠错、用户说"识别错了"、并且给出了正确类别
        （只说"错了"而不说"对的是什么"，对训练没有增量信息）。
        标注本身可以留着 pending —— 训练集导出默认只取 `confirmed`。
        """
        return (
            self.category == 'recognition'
            and self.is_correct is False
            and self.corrected_pest_id is not None
        )

    def translation_source_texts(self):
        """第 85 批：反馈内容与管理员回复都参与指纹（改任意一处都要重译）"""
        return [self.suggestion, self.admin_reply]

    def has_any_translation(self):
        """只要有一份译文就算"有译文"（反馈内容与回复是两条独立的信息）"""
        return bool(
            (self.suggestion_en or '').strip() or (self.admin_reply_en or '').strip()
        )

    class Meta:
        verbose_name = "用户反馈"
        verbose_name_plural = verbose_name
        ordering = ['-timestamp']  # 默认按时间倒序排列
        # 第 286 批：管理端列表 = "status/category + 时间倒序"，核验队列 = "verify_status"。
        # 这些字段此前全无索引（全表扫）。
        indexes = [
            models.Index(fields=['status', '-timestamp'], name='fb_status_ts_idx'),
            models.Index(fields=['category', '-timestamp'], name='fb_cat_ts_idx'),
            models.Index(fields=['verify_status'], name='fb_verify_idx'),
            models.Index(fields=['is_correct'], name='fb_correct_idx'),
        ]


class News(models.Model):
    """
    Industry news and updates.
    """
    # 新闻分类选项
    CATEGORY_CHOICES = (
        ('policy', '政策解读'),
        ('tech', '农业技术'),
        ('market', '市场动态'),
        ('report', '行业报告'),
        ('notice', '通知公告'),
    )
    
    title = models.CharField(max_length=200, verbose_name="新闻标题")  # 新闻标题字段
    content = models.TextField(verbose_name="新闻内容")  # 新闻内容字段
    # 第 72 批：新闻是管理员维护的内容数据，英文界面下需要英文标题与正文
    title_en = models.CharField(max_length=200, blank=True, default='', verbose_name="新闻标题（英文）")
    content_en = models.TextField(blank=True, default='', verbose_name="新闻内容（英文）")
    image = models.ImageField(upload_to='news_images/', blank=True, null=True, verbose_name="新闻图片")  # 新闻图片字段
    source = models.CharField(max_length=100, blank=True, null=True, verbose_name="来源")  # 来源字段
    # 第 72 批：来源是机构名（如"中国气象局"），英文界面下需要英文写法
    source_en = models.CharField(max_length=100, blank=True, default='', verbose_name="来源（英文）")
    author = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True,
                               verbose_name="发布人")  # 发布人外键
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='notice', 
                               verbose_name="新闻分类")  # 新闻分类字段
    tags = models.CharField(max_length=255, blank=True, null=True, verbose_name="标签")  # 标签字段，多个标签用逗号分隔
    is_published = models.BooleanField(default=True, verbose_name="是否发布")  # 是否发布字段
    # 第 38 批：定时发布。为空=立即生效；设为未来时间则到点才对外可见（管理员始终可见）。
    published_at = models.DateTimeField(
        null=True, blank=True, verbose_name="定时发布时间",
        help_text="留空表示立即发布；填未来时间则到点才对外可见",
    )
    # 第 399 批：行业动态页 P0 改造 —— 头条精选 / 手工摘要 / 阅读量。
    # 为什么这三个字段要一起加：
    #   · is_featured：列表页要把"头条精选"从普通网格里提出来做大卡片，
    #     没有显式标记就只能按分类/时间猜，运营无法指定哪一条更重要；
    #     db_index 是因为列表接口每次打开都会按它筛一遍（featured=1）。
    #   · summary：卡片摘要原本由正文硬截断前 160 字得到，长文语义断裂、卡片高矮不齐；
    #     让编辑用一句话写清重点，为空时前端仍回退正文截断（兼容历史数据）。
    #   · views：前端卡片一直留着阅读量位置，但模型从未存过这个值（所以一直没显示）；
    #     "最热"排序也需要一个真实数据源，由详情接口按浏览者去重累加。
    is_featured = models.BooleanField(default=False, db_index=True, verbose_name="头条精选")
    summary = models.CharField(max_length=200, blank=True, default='', verbose_name="摘要")
    views = models.IntegerField(default=0, verbose_name="阅读量")
    # 第 401 批：行业动态清单第二轮 P1 —— 原文链接 / 关联病害。
    # 为什么加：
    #   · external_url：新闻多是转载的行业资讯，读者需要能跳到原文核对；
    #     同时"来源"只是一个机构名，无法定位到具体文章。
    #   · related_pests：把行业动态接进病害知识体系（P1-5）—— 用户看到
    #     "番茄晚疫病预警"的新闻时，可以从卡片直达百科词条；反向由
    #     PestDetailView 用 related_name='related_news' 取相关新闻。
    #     多对多而不是单个外键：一条新闻经常同时提到多个作物/病害。
    external_url = models.URLField(max_length=500, blank=True, default='', verbose_name="原文链接")
    related_pests = models.ManyToManyField(
        PestInfo, blank=True, related_name='related_news', verbose_name="关联病害",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    def __str__(self):
        return self.title

    @property
    def is_pending_schedule(self):
        """是否还在等待定时时间（到点前对用户不可见）"""
        return bool(self.published_at and self.published_at > timezone.now())

    @property
    def is_visible_to_public(self):
        """对普通用户是否可见：已发布 且 未处于"等待定时"状态"""
        return bool(self.is_published and not self.is_pending_schedule)

    class Meta:
        verbose_name = "行业新闻"
        verbose_name_plural = verbose_name
        ordering = ['-created_at']  # 默认按创建时间倒序排列


class NewsSubscription(models.Model):
    """
    第 402 批（行业动态清单 P2-11）：行业动态订阅。

    为什么要独立一张表而不是复用关注关系：订阅的粒度是"内容分类 / 具体病害"，
    与"关注某人"是两套语义；而且同一个人可以同时订阅"政策分类"和"番茄晚疫病"，
    发布扇出时要按两种 target 并集去重（同一人最多收到一条）。
    """

    TARGET_CHOICES = (
        ('category', '分类'),
        ('pest', '病害'),
    )

    user = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE,
        related_name='news_subscriptions', verbose_name='订阅用户',
    )
    target_type = models.CharField(
        max_length=20, choices=TARGET_CHOICES, default='category', verbose_name='订阅类型',
    )
    #: target_type='category' 时使用（取值 ∈ News.CATEGORY_CHOICES）
    category = models.CharField(max_length=20, blank=True, default='', verbose_name='订阅分类')
    #: target_type='pest' 时使用
    pest = models.ForeignKey(
        PestInfo, on_delete=models.CASCADE, null=True, blank=True,
        related_name='news_subscriptions', verbose_name='订阅病害',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '行业动态订阅'
        verbose_name_plural = verbose_name
        ordering = ['-created_at']
        # ⚠️ 刻意**不加** unique_together：category / pest 都可为空，而 NULL 在多数
        # 数据库里互不相等，"同一用户重复订阅"拦不住（SQLite/MySQL 都一样）。
        # 唯一性由 NewsSubscriptionSerializer.validate() 显式查重（第 402 批）。

    def __str__(self):
        target = f'病害 {self.pest_id}' if self.target_type == 'pest' else f'分类 {self.category}'
        return f'{self.user_id} → {target}'


# ============================================================================
# 第 43 批修复：把"卫星模型模块"在这里统一导入一次
# ----------------------------------------------------------------------------
# Django 只会自动导入每个应用的 `models` 模块；放在别的文件里的模型
# （models_forum / models_notify / models_social / models_report /
#   models_message / models_points）必须有人 import 它们才会被注册。
#
# 之前它们只在"加载了 urls.py"的进程里被间接导入（urls → views → models_xxx），
# 于是出现一个很隐蔽的事故：在**只 import 了 api.models 的进程**里（例如
# `manage.py shell` 里直接删用户），Django 的删除收集器根本不知道 `PointLog`
# 这些表的存在，删用户时**不会级联**，最终在 COMMIT 时抛
# `IntegrityError: FOREIGN KEY constraint failed` —— 用户根本删不掉。
#
# 放在文件**末尾**导入：此时 CustomUser / Post 等都已定义好，不存在循环导入问题。
# 这样任何 import 了 `api.models` 的进程都能拿到全部模型。
# ============================================================================
from . import models_audit  # noqa: E402,F401  第 146 批：管理操作日志
from . import models_auth_event
from . import models_model_version  # noqa: F401,E402  第 528 批：模型版本登记  # noqa: E402,F401  第 509 批：认证事件留存
from . import models_assistant  # noqa: E402,F401  第 193 批：智能回答助手（会话 / 消息）
from . import models_assistant_ops  # noqa: E402,F401  系统助手（管理端运维侧）的观测表
from . import models_health  # noqa: E402,F401  第 158 批：系统健康快照
from . import models_calendar  # noqa: E402,F401
from . import models_expert  # noqa: E402,F401
from . import models_forum  # noqa: E402,F401
from . import models_message  # noqa: E402,F401
from . import models_notify  # noqa: E402,F401
from . import models_points  # noqa: E402,F401
from . import models_report  # noqa: E402,F401
from . import models_social  # noqa: E402,F401
# 第 231 批：**必须在这里导入**。Django 只会自动加载 `api/models.py` 这一个模块；
# `DeviceToken` 定义在 `models_token.py`，不被导入时它就不在 app registry 里 ——
# 后果不是"模型用不了"，而是更隐蔽：**删用户时 Django 的 collector 不知道还有这张表**，
# 于是留下孤儿行，直到 COMMIT 才由 SQLite 外键检查报 `FOREIGN KEY constraint failed`。
# 实测：E2E 清理临时账号时踩到；正常请求路径因为 views 里 import 过反而没事 ——
# 这种"看运气"的 bug 必须收敛成唯一入口。
from . import models_token  # noqa: E402,F401
# 第 439 批：同理 —— `GuestTrialQuota` 不在这里被导入，删游客账号时
# 收集器就不知道有这张表；而"删游客账号"正是本功能唯一的清理路径，
# 一旦漏级联，prune_guests 会在 COMMIT 处报 FOREIGN KEY constraint failed。
from . import models_guest  # noqa: E402,F401
from . import models_threshold  # noqa: E402,F401  第 450 批：置信度阈值
