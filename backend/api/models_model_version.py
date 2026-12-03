"""
模型版本登记（第 528 批）
============================================================================

## 为什么需要这张表

系统里此前**没有任何地方记得住"线上跑的是哪一版权重"**：

- 识别记录只存结果，不存"这是哪一版模型判的"；
- 换一次 `best.pt` 就换了行为，但没有记录、没有指标、没法回滚；
- 更危险的是：**权重换了、标签映射没换**（或反过来）—— 类别会整体错位，
  而界面看起来"有结果、有置信度"，没人会发现。

这张表解决三件事：

1. **可追溯**：每条识别记录能回答"是 v1.2 判的，还是 v1.3"；
2. **可回滚**：同时存在多行历史版本，`is_active` 指向当前线上那版；
3. **防错位**：`classes_sha256` 是**标签映射的指纹**。换个权重但类别表变了时，
   激活会被拒绝（除非显式 `--force`），避免"静默错位"这种最难排查的事故。

## 字段说明

| 字段 | 含义 |
|---|---|
| `name` | 人类可读版本名，如 `v1.2-yolov8n-39cls`（唯一） |
| `weights_sha256` | 权重文件指纹。同内容不同文件名也能认出来 |
| `classes_sha256` | 标签映射（`{id: 名称}`）的指纹，用于防类别错位 |
| `classes` | 标签映射快照本身（几十条，存下来才能事后比对） |
| `trained_at` | 训练完成时间（不是登记时间） |
| `metrics` | 评估指标快照，如 `{"mAP50": 0.915, "P": 0.878, "R": 0.896}` |
| `is_active` | 当前线上在用的版本。数据库层面约束"最多一行 True" |
| `notes` | 训练数据来源/改动说明 |

## 为什么 `is_active` 要在数据库上加约束

应用层写在视图中很容易漏（并发激活两个版本、后台误点两次），
一旦出现两行 True，"线上到底哪版"就说不清了。用 `UniqueConstraint(... condition=Q(is_active=True))`
让数据库兜底 —— 这类"只能有一个"的语义，交给数据库比交给代码可靠。
"""

from django.conf import settings
from django.db import models


class ModelVersion(models.Model):
    """一条权重（一次训练产物）的登记记录。"""

    name = models.CharField('版本名', max_length=120, unique=True)
    weights_sha256 = models.CharField('权重指纹', max_length=64, blank=True, default='')
    classes_sha256 = models.CharField('标签映射指纹', max_length=64, blank=True, default='')
    classes = models.JSONField('标签映射快照', default=dict, blank=True)
    trained_at = models.DateTimeField('训练完成时间', null=True, blank=True)
    metrics = models.JSONField('评估指标', default=dict, blank=True)
    is_active = models.BooleanField('当前线上版本', default=False, db_index=True)
    notes = models.TextField('备注', blank=True, default='')
    created_at = models.DateTimeField('登记时间', auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='registered_model_versions',
        verbose_name='登记人',
    )

    class Meta:
        verbose_name = '模型版本'
        verbose_name_plural = verbose_name
        ordering = ['-is_active', '-created_at']
        constraints = [
            # 只能有一个"当前线上版本"（部分唯一索引）
            models.UniqueConstraint(
                fields=['is_active'],
                condition=models.Q(is_active=True),
                name='uniq_active_model_version',
            ),
        ]

    def __str__(self):
        return f'{self.name}{"（线上）" if self.is_active else ""}'

    def save(self, *args, **kwargs):
        """激活本行时，把其它版本取消激活 —— 让"切换版本"只有一条代码路径。"""
        if self.is_active:
            ModelVersion.objects.exclude(pk=self.pk).filter(is_active=True).update(is_active=False)
        super().save(*args, **kwargs)

    @classmethod
    def active(cls):
        """当前线上版本；没有登记过则返回 None（页面/接口都要能接受 None）。"""
        return cls.objects.filter(is_active=True).first()
