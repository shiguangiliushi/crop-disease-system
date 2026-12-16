"""模型能力标注：哪些词条"拍照能认出来"（第 610 批）

## 为什么需要

知识库扩到 65 条后，**百科词条数 ≠ 模型可识别类数**：
模型只有 39 个类（含背景），而百科有 65 条。用户翻到「黄瓜霜霉病」看完百科，
拿照片去识别却认不出——因为模型里根本没有这一类。

这不是 bug，是**能力边界没说清**。与其让用户在识别失败后自己猜，
不如在百科上直接标出来：这条能拍、那条只能当资料看。

## 判定方式

模型类名（`Apple___Apple_scab` 这种）→ `pest_lookup.find_pest_info()` → 词条。
这个匹配就是识别流程本身在用的那一套，所以标注与真实能力**同源**，
不会出现"标了能认、实际认不出"。

只排除 `Background_without_leaves`（背景/无叶片，不是病害）；
`*_healthy` 保留 —— 模型能认健康叶片，这正是它的能力之一。
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def model_supported_identifiers() -> frozenset[str]:
    """返回"模型能输出"的词条 `english_identifier` 集合（进程内缓存一次）。

    延迟导入 `AIService`：`ai_service` 反过来要 import 本模块的 `find_pest_info`，
    模块级导入会成环。
    """
    from .ai_service import AIService

    from .pest_lookup import find_pest_info

    identifiers: set[str] = set()
    for class_name in getattr(AIService, 'class_names', []) or []:
        if 'background' in str(class_name).lower():
            continue
        # `find_pest_info` 返回 `(词条或 None, 命中方式说明)`
        pest, _how = find_pest_info(str(class_name))
        identifier = (getattr(pest, 'english_identifier', '') or '').strip()
        if identifier:
            identifiers.add(identifier)
    return frozenset(identifiers)


def is_model_supported(identifier: str | None) -> bool:
    """该词条是否在模型可识别范围内。"""
    ident = (identifier or '').strip()
    if not ident:
        return False
    return ident in model_supported_identifiers()


def _clear_cache(**kwargs):  # noqa: ARG001 —— 信号处理器要收 sender/instance 等参数
    """词条变动时清掉缓存。

    没有这一步，缓存会把**上一个测试用例的库内容**带进下一个用例
    （全量跑时 `AssistantTests` 就因为拿到了空集合而失败；单跑却通过）。
    生产上还有一层意义：后台新增/改名词条后，能力标注不必重启进程才更新。
    """
    model_supported_identifiers.cache_clear()


from django.db.models.signals import post_delete, post_save  # noqa: E402

from .models import PestInfo  # noqa: E402

post_save.connect(_clear_cache, sender=PestInfo, dispatch_uid='model_capabilities_save')
post_delete.connect(_clear_cache, sender=PestInfo, dispatch_uid='model_capabilities_delete')
