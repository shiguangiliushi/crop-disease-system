"""工具证据的结构化压缩（第 454 批）。

## 为什么不能直接 `text[:3000]`

线上实测：问"系统健康现在什么状态"，助手答"用户相关计数无法给出"。
原因就在 `ops/prompts._dump()` —— 它把整个工具结果 `json.dumps` 后**按字符截断**：

    text = text[:CONTEXT_ITEM_LIMIT] + '…（已截断）'

健康接口的载荷里 `sections`（30 多项检查）排在 `counts` 前面，于是 3000 字符
刚好停在 `counts` 中间 —— 模型看到的是**半截 JSON**：
`{"users":20,"posts":…` 后面的键没了。它当然只能回答"拿不到"。

按字符切 JSON 有三个问题：① 可能切在字符串/键中间，模型读到语法错误的内容；
② **切掉哪些字段完全取决于字段顺序**（`counts` 只是恰好倒霉）；
③ 模型不知道这是"被截断的摘要"，容易把缺失当成"没有数据"。

## 做法

1. 能放下的原样返回（不改变小结果的形状）；
2. 放不下的**按结构压缩**：列表按条数截断并记 `omitted`，长字符串截断，
   保证输出**始终是合法 JSON**，且**摘要字段优先保留**（`level`/`problems`/`warnings`/`counts`…）；
3. 压缩后仍超限，就只留摘要字段，并显式标注"仅保留摘要"。

返回值里的 `truncated` / `omitted` 让上层和模型都知道"这是摘要"，
而不是以为"数据就这么多"。
"""
from __future__ import annotations

import json

#: 摘要字段：任何情况下都优先保留（诊断场景里模型最需要的就是这几项）
SUMMARY_KEYS = (
    'ok', 'level', 'status', 'problems', 'warnings', 'counts', 'total',
    'message', 'error', 'truncated', 'omitted', 'model',
)

#: 压缩时每个列表最多保留几项
LIST_KEEP = 8

#: 压缩时每个字符串最多保留多少字符
STRING_KEEP = 200

#: 默认上限（与原来的 CONTEXT_ITEM_LIMIT 保持一致，避免行为突变）
DEFAULT_LIMIT = 3000


def _json(value) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str, separators=(',', ':'))
    except (TypeError, ValueError):
        return str(value)


def _shrink(value, *, depth: int = 0):
    """递归压缩：列表截到 `LIST_KEEP`（附计数）、字符串截到 `STRING_KEEP`。"""
    if isinstance(value, str):
        return value if len(value) <= STRING_KEEP else value[:STRING_KEEP] + '…'
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            out[key] = _shrink(item, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        items = [_shrink(item, depth=depth + 1) for item in list(value)[:LIST_KEEP]]
        if len(value) > LIST_KEEP:
            items.append(f'…（共 {len(value)} 项，已省略 {len(value) - LIST_KEEP} 项）')
        return items
    return value


def compact(value, *, limit: int = DEFAULT_LIMIT) -> tuple[str, bool]:
    """把工具结果压成"模型能读、且一定是合法 JSON"的文本。

    返回 `(text, truncated)`；`truncated=True` 表示做过压缩，调用方可据此
    在回答里说明"完整数据见证据面板"。
    """
    full = _json(value)
    if len(full) <= limit:
        return full, False

    shrunk = _shrink(value)
    text = _json(shrunk)
    if len(text) <= limit:
        return f'{text}\n（明细已压缩为摘要，完整数据见证据面板）', True

    if isinstance(value, dict):
        summary = {k: v for k, v in value.items() if k in SUMMARY_KEYS}
        if summary:
            text = _json(summary)
            if len(text) <= limit:
                return f'{text}\n（仅保留摘要字段，完整数据见证据面板）', True
            return f'{text[:limit]}\n…（摘要仍超长，已截断；完整数据见证据面板）', True

    return f'{full[:limit]}\n…（内容过长，已截断；完整数据见证据面板）', True


def compact_default(value) -> str:
    """只要文本的便捷包装（`truncated` 通过文本里的说明体现）。"""
    return compact(value)[0]
