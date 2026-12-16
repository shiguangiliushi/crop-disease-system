"""助手回答里的"能力边界"提示（第 612 批）

## 为什么

百科已经标了"这条模型能不能认出来"（第 610 批）。但助手回答是另一条路径：
用户问「黄瓜霜霉病打什么药」，助手会照着百科内容答得很好 ——
他却可能以为"既然答得这么细，那拍照应该也能认"。

于是同一件事出现两种口径：百科说"仅百科参考"，助手却一字不提。
这里把助手侧补齐：当**引用的词条全都不在模型覆盖范围内**时，回答末尾追加一句
"本条回答来自百科资料，该病害暂不在拍照识别范围内"。

## 边界（克制的地方）

- **有一条能认就不提示**：回答里若同时引用了"番茄晚疫病（可识别）"和一条新词条，
  用户拿照片去拍至少能命中前一条，不必再泼一盆冷水；
- 只在**有引用**时提示：`no_source` / `no_llm` 这类降级回答不追加，
  否则会把"没查到"和"查到了但不可识别"混为一谈；
- 不改变答案原文与引用列表，只追加一句带括号的提醒。
"""
from __future__ import annotations

import logging

from api.model_capabilities import is_model_supported
from api.models import PestInfo

from . import prompts

logger = logging.getLogger(__name__)


def uncovered_names(citations: list[dict] | None) -> list[str]:
    """引用里**不在模型覆盖范围**的词条名（去重、保持引用顺序）。

    返回空列表有两种含义，调用方都当成"不需要提示"：
      ① 一条引用都没有；② 至少有一条是可识别的。
    """
    ids = []
    for cite in citations or []:
        try:
            ids.append(int(cite.get('pest_id')))
        except (TypeError, ValueError):
            continue
    if not ids:
        return []

    rows = {row.pk: row for row in PestInfo.objects.filter(pk__in=ids)}
    uncovered: list[str] = []
    for pk in ids:
        row = rows.get(pk)
        if row is None:
            continue
        if is_model_supported(row.english_identifier):
            return []          # 有一条能认 → 不提示（见模块文档"边界"）
        name = (row.name or '').strip()
        if name and name not in uncovered:
            uncovered.append(name)
    return uncovered


def append_notice(answer: str, citations: list[dict] | None,
                  lang: str = prompts.DEFAULT_LANG) -> tuple[str, list[str]]:
    """在回答末尾追加能力边界提示。

    :returns: `(新回答, 不可识别的词条名列表)`；列表为空表示未追加。
    """
    if not answer:
        return answer, []
    names = uncovered_names(citations)
    if not names:
        return answer, []
    notice = prompts.capability_notice(lang)
    if notice in answer:        # 幂等：流式/同步都跑一遍时不重复追加
        return answer, names
    return f'{answer.rstrip()}\n\n{notice}', names
