"""逐叶结果的汇总结论（第 552 批）

## 为什么需要

多叶图里，39 类整图分类器常给出与逐叶结果矛盾的结论（实测：8 片叶全是番茄早疫病
0.75~0.93，整图却判成"葡萄黑腐病"）。根因是整图模型训练于 PlantVillage 整图，
多叶缩放后认不准。

前端需要一句话结论，否则用户看到"主结论葡萄黑腐 + 8 片叶全说番茄早疫"会更困惑。

## 设计

- 按叶片数投票，**置信度加权**（同一类取平均）；票数相同时比加权置信度；
- 只统计 status 不是 error 的叶片（分类/检测失败的叶不该拉票）；
- 返回结构固定，空输入返回 `{'total': 0, 'top': None, 'items': []}`，
  调用方不需要判空。

⚠️ 注意它的定位：这是**展示用的汇总**，不改变识别接口原有的 `disease` / `identifier`
字段。整图结论仍保留——检测器只覆盖 17 类，剩下 22 类只有整图模型能识别。
"""

from __future__ import annotations


def summarize_leaves(leaves) -> dict:
    """把 `leaves` 数组汇总成前端可直接渲染的一句话结论。"""
    if not leaves:
        return {'total': 0, 'top': None, 'items': []}

    buckets: dict[str, dict] = {}
    for leaf in leaves:
        if not isinstance(leaf, dict):
            continue
        if (leaf.get('status') or '') == 'error':
            continue
        # 逐叶的主标签是检测器给的那一类（第 539 批），分类器的 identifier 不算
        identifier = leaf.get('detector_identifier') or ''
        if not identifier:
            continue
        confidence = leaf.get('detector_confidence')
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = 0.0

        bucket = buckets.setdefault(identifier, {
            'identifier': identifier,
            'disease': leaf.get('detector_disease') or '',
            'count': 0,
            'confidence_sum': 0.0,
        })
        bucket['count'] += 1
        bucket['confidence_sum'] += confidence
        if not bucket['disease'] and leaf.get('detector_disease'):
            bucket['disease'] = leaf['detector_disease']

    if not buckets:
        return {'total': len(leaves), 'top': None, 'items': []}

    items = []
    for bucket in buckets.values():
        count = bucket['count']
        items.append({
            'identifier': bucket['identifier'],
            'disease': bucket['disease'],
            'count': count,
            'avg_confidence': round(bucket['confidence_sum'] / count, 4) if count else 0.0,
        })

    # 先比票数，再比平均置信度（同样的票数时，判得更稳的那个排前面）
    items.sort(key=lambda item: (item['count'], item['avg_confidence']), reverse=True)
    return {'total': len(leaves), 'top': items[0], 'items': items}


#: 视为"健康/无病斑"的标识（整图模型里健康类的标识形如 `Healthy_xxx`）
HEALTHY_HINTS = ('healthy', '健康')


def _is_healthy(*labels: str) -> bool:
    """标签是否表示"健康/未检出"（大小写与中英文都覆盖）。"""
    text = ' '.join(str(x or '') for x in labels).lower()
    return any(hint in text for hint in HEALTHY_HINTS)


def build_consistency(leaves_summary: dict, image_disease: str, image_identifier: str = '',
                      image_confidence=None) -> dict | None:
    """逐叶结论与整图结论是否一致（第 587 批）。

    ==================================================================
    为什么需要这个字段
    ==================================================================
    552 批已经让"逐叶结论"作为主展示，但实测仍会出现**同一屏两个相反结论**：

        逐叶检测：葡萄黑腐病 ×1（平均置信度 91%）
        整图分类：未检测到明显病斑，植株看起来健康（把握较大 90%）

    农业场景里，"模型自己说两者不一致"远比"强行给一个结论"可信：
    用户可以据此换一张更清晰的近景、或按人工经验复核。所以这里不做取舍，
    只把冲突**显式标出来**，由前端提示。

    返回 None 表示无法判断（没有逐叶结果，或逐叶没给出识别标签）——
    这种情况前端不提示，避免无谓告警。
    """
    top = (leaves_summary or {}).get('top') or {}
    leaf_identifier = (top.get('identifier') or '').strip()
    leaf_disease = (top.get('disease') or '').strip()
    if not leaf_identifier and not leaf_disease:
        return None

    image_identifier = (image_identifier or '').strip()
    image_disease = (image_disease or '').strip()

    leaf_healthy = _is_healthy(leaf_identifier, leaf_disease)
    image_healthy = _is_healthy(image_identifier, image_disease)

    # 两边都判健康、或两边指向同一类 → 一致
    same_identifier = bool(leaf_identifier) and leaf_identifier.lower() == image_identifier.lower()
    agree = (leaf_healthy and image_healthy) or same_identifier

    # 同一病害的中文名可能因词条不同而略有差异，名字相同也算一致
    if not agree and leaf_disease and image_disease and leaf_disease == image_disease:
        agree = True

    return {
        'agree': agree,
        'leaf_identifier': leaf_identifier,
        'leaf_disease': leaf_disease,
        'leaf_confidence': top.get('avg_confidence'),
        'image_identifier': image_identifier,
        'image_disease': image_disease,
        'image_confidence': image_confidence,
        'leaf_healthy': leaf_healthy,
        'image_healthy': image_healthy,
    }
