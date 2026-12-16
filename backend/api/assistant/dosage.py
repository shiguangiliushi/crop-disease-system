"""用药字段的**代码侧校验**（第 593 批）

================================================================================
为什么提示词里写了还要再校验一次
================================================================================
`prompts.py` 的 system prompt 已经明确要求：

    「涉及农药时原样引用词条里给出的药剂名称、稀释倍数、安全间隔期、
      每季最多使用次数、施药间隔天数，不得四舍五入、不得省略安全间隔期。」

但那是**约束模型的文字**，不是保证。模型可能：
  · 只写"用霜脲·锰锌喷雾"，把稀释倍数漏了；
  · 写了倍数却漏掉安全间隔期（采摘前多久停药 —— 漏了会导致农残超标）；
  · 直接用训练知识里的通用剂量，而不是词条里的校准值。

农业场景里漏掉安全间隔期是**事故级**问题，不能只靠"模型应该会遵守"。
所以在模型输出之后再做一次结构性比对：

    词条里有 → 回答里必须有；缺了就**显式追加提醒**，并记进 `usage` 供看板统计。

## 为什么只校验"词条里有"的字段

38 条语料里有些条目本来就没写稀释倍数（例如只给了栽培措施）。要求模型写出
资料里没有的数字，只会逼它编 —— 那比缺字段更糟。所以校验范围严格限定为
**上下文里出现过的字段**。

## 为什么是"追加提醒"而不是"拦截重写"

  · 拦截等于丢弃一次已经付费的生成结果，且用户等更久；
  · 缺一个字段不代表整条回答不可用（症状/防治部分可能完全正确）；
  · 追加一句"以农药标签为准"既补上了安全提示，也明确告诉用户信息不全。

真正的红线（禁用农药）由 `guard.py` 与提示词处理，不在这里。
"""

from __future__ import annotations

import re

#: 字段 → (中文名, 英文名, 判定"词条里有"的正则)
#:
#: 正则刻意写宽：语料里的写法很杂（"600 倍液" / "稀释 800 倍" / "1500～2000 倍"）。
#: 宁可多判"有"（少提醒一次），也不要误判"没有"（把正确回答标成缺字段）。
FIELDS = {
    'dilution': (
        '稀释倍数',
        'dilution ratio',
        re.compile(r'(\d+\s*[~～\-—至]\s*\d+\s*倍|\d+\s*倍(液|喷雾)?|稀释)'),
    ),
    'interval': (
        '安全间隔期',
        'pre-harvest interval',
        re.compile(r'(安全间隔|间隔期|采摘前|采收前)'),
    ),
    'times': (
        '每季使用次数',
        'max applications per season',
        re.compile(r'(每季|每茬|一季|最多使用\s*\d+\s*次|使用次数)'),
    ),
}

#: 出现这些词才认为"这条回答涉及用药"（否则不该要求它写剂量）
_PESTICIDE_HINTS = ('药', '剂', '倍液', '喷雾', '喷施', '拌种', '灌根', '熏蒸')

#: 回答侧判定"已经写了该字段"的宽松匹配
_ANSWER_PATTERNS = {
    'dilution': re.compile(r'(\d+\s*[~～\-—至]\s*\d+\s*倍|\d+\s*倍(液|喷雾)?|稀释)'),
    'interval': re.compile(r'(安全间隔|间隔期|采摘前|采收前|停药)'),
    'times': re.compile(r'(每季|每茬|一季|使用\s*\d+\s*次|\d+\s*次)'),
}

NOTICE = {
    'zh': '（提醒：本条未写出{fields}，实际用药请以农药标签与当地植保意见为准。）',
    'en': '(Note: this answer omits the {fields}; follow the product label and local '
          'plant-protection advice when spraying.)',
}


def _mentions_pesticide(text: str) -> bool:
    return any(hint in (text or '') for hint in _PESTICIDE_HINTS)


def check_dosage(answer: str, knowledge: str, *, lang: str = 'zh') -> list[str]:
    """返回**回答里缺失、但词条里明确有**的字段键（`dilution` / `interval` / `times`）。

    返回空列表表示无需提醒（词条没写、或回答写全了、或整段不涉及用药）。
    """
    answer = answer or ''
    knowledge = knowledge or ''
    if not answer or not knowledge:
        return []
    if not _mentions_pesticide(knowledge):
        return []

    missing = []
    for key, (_zh, _en, knowledge_pattern) in FIELDS.items():
        if not knowledge_pattern.search(knowledge):
            continue          # 词条本身没这个字段 → 不要求回答写
        if not _ANSWER_PATTERNS[key].search(answer):
            missing.append(key)
    return missing


def notice_text(missing: list[str], *, lang: str = 'zh') -> str:
    """把缺失字段拼成一句**给用户看**的提醒。"""
    if not missing:
        return ''
    code = 'en' if str(lang).lower().startswith('en') else 'zh'
    names = [FIELDS[key][1 if code == 'en' else 0] for key in missing if key in FIELDS]
    if not names:
        return ''
    joiner = ', ' if code == 'en' else '、'
    return NOTICE[code].format(fields=joiner.join(names))


def append_notice(answer: str, knowledge: str, *, lang: str = 'zh') -> tuple[str, list[str]]:
    """校验并追加提醒。

    返回 `(新正文, 缺失字段列表)`；无需提醒时原样返回且列表为空 ——
    调用方据此决定是否往 `usage` 里记一笔。
    """
    missing = check_dosage(answer, knowledge, lang=lang)
    if not missing:
        return answer, []
    text = notice_text(missing, lang=lang)
    if not text:
        return answer, missing
    return f'{answer.rstrip()}\n\n{text}', missing
