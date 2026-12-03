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
