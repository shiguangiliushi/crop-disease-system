"""识别模型版本登记。

每版权重记录：名称、权重与标签映射指纹、评估指标、是否线上。用来：

1. 识别记录可追溯到"哪一版判的"；
2. 换版本可回滚（`is_active` 同时只有一行）；
3. 激活时校验标签映射指纹，拦住"换了权重没换标签"导致的类别错位。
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
