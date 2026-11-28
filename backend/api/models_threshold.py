"""置信度阈值（第 450 批）。

## 为什么要有这张表

模型对 39 个类别给出的置信度并不等价：`Apple___healthy` 通常 0.95+，
而 `Tomato___Late_blight` 和 `Tomato___Early_blight` 在早期病斑上经常落在 0.4~0.6。
此前只有一个"能不能出结果"的隐含判断，管理员**没有任何地方**能表达
"这个类别我把线画在 0.6，低于 0.6 要在界面上标出来，别当成确诊"。

这张表就是那条线：**按类别**存一个最小置信度，未配置时用全局默认
（`settings.AI_MIN_CONFIDENCE`，默认 0.35）。

## 为什么不直接丢结果

低于阈值**不要丢弃** —— 农业场景里"看起来像晚疫病但只有 0.42"
比"什么都没识别出来"更有用，关键在于**标注出来让人复核**。
所以阈值只影响响应里的 `low_confidence` 标记与界面提示，
不影响 `DetectionHistory` 里记录的原始置信度。
"""
from django.conf import settings
from django.db import models


class ModelThreshold(models.Model):
    """一个模型类别的置信度下限（未配置的类别用全局默认）。"""

    #: 模型类名（如 `Tomato___Late_blight`）。用字符串而不是 class_id：
    #: 换模型时 class_id 会漂移，字符串至少能在保存时校验"这个类还在不在"。
    identifier = models.CharField('类别标识', max_length=120, unique=True, db_index=True)

    #: 0~1 的小数；低于它就在响应里标 `low_confidence`
    min_confidence = models.FloatField('最小置信度', default=0.35)

    note = models.CharField('备注', max_length=200, blank=True, default='')

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='model_thresholds', verbose_name='最后修改人',
    )
    updated_at = models.DateTimeField('最后修改时间', auto_now=True)

    class Meta:
        verbose_name = '模型置信度阈值'
        verbose_name_plural = '模型置信度阈值'
        ordering = ['identifier']

    def __str__(self):
        return f'{self.identifier} ≥ {self.min_confidence:.2f}'
