"""助手检索的**离线评测集**（第 590 批）

================================================================================
为什么需要它（以及为什么现在才做）
================================================================================
豆包给的那份 RAG 改进清单里，第一条是"按 `no_source` 缺词榜补语料"。
但线上实测数据是：

    助手回答 49 条 · `no_source` = 0 条 · `verdict='useless'` = 1 条（无备注）

**缺词榜是空的**，所以那条建议没有数据可依。同时也没有任何东西能把
"改了检索/提示词之后有没有变好"量出来 —— 这正是评测集要补的空白：

  · 没有流量 → 用**固定问题集**代替真实流量做回归；
  · 没有指标 → 用 top-1 / top-3 命中率代替主观判断；
  · 没有 baseline → 每次改完跑一遍，数字退步就看得见。

## 与 `check_assistant` 的分工

`check_assistant` 是**体检**：配置齐不齐、连通性真不真、语料在不在，
顺带拿**一个**样例问题走一遍检索。
本模块是**评测**：一组问题、每个都有期望命中词条，输出命中率。
两者都不调模型（不花钱），所以可以随时跑。

## 用例怎么来的

两条来源，都写进 `note` 里，避免以后有人以为是拍的：

1. `来源: 线上日志` —— 生产库里真实出现过的提问（含 🌽呢 / 🍇呢 这种极短问法、
   "这张图片里的作物怎么了？"这类带识别锚点的问法）；
2. `来源: 词条锚点` —— 从 38 条词条名派生的"直接点名"问法，
   用来钉住"用户明确说了病名就必须命中"这条底线。

## 判定口径

- **top-1 命中**：第 1 条命中的词条在 `expect` 里；
- **top-3 命中**：前 3 条里有任意一条在 `expect` 里；
- **无召回**：一条都没命中（线上会走 `no_source` 降级）。

`expect` 用 `english_identifier`（词条唯一标识），不用中文名 —— 改名不该让评测失效。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EvalCase:
    """一条评测用例。"""

    question: str
    expect: list[str] = field(default_factory=list)
    note: str = ''
    #: 识别结果锚点（模拟"从识别页带着病害来提问"）
    pest_identifier: str = ''
    #: 期望的最小命中层级：'top1' / 'top3' / 'none'（'none' 用于"应当拒答"的用例）
    min_level: str = 'top3'
    #: 期望的作物（第 592 批）。用于"作物级提问"：用户只说了作物（🌽呢），
    #: 此时**不该**钉死具体某个词条 —— 只要 top-1 属于这个作物就算对，
    #: 否则站内热度一变（排序依据）用例就无故变红。
    expect_crop: str = ''
    #: **不允许出现**在 top-k 里的词条（第 591 批）。
    #: 用于"问番茄别答土豆"这类跨作物错误 —— 只靠 expect 判不出来：
    #: 命中正确的第 1 条、第 2 条却是另一个作物，用户照样会照着打错药。
    forbid: list[str] = field(default_factory=list)


#: 固定评测集。新增用例时**写清 note 来源**，不要写成互相抄的近义句 ——
#: 一个句式覆盖一次真实场景就够了，凑数只会让命中率虚高。
EVAL_CASES: list[EvalCase] = [
    # ── 线上日志里真实出现过的问题 ──────────────────────────────────────
    EvalCase(
        question='草莓健康栽培要注意什么？',
        expect=['strawberry___healthy'],
        note='来源: 线上日志（用户问健康栽培）',
        min_level='top1',
    ),
    EvalCase(
        question='苹果有哪些病害，该怎么防治',
        # ⚠️ 用词条表里的 `english_identifier`（`apple_scab`），不是训练集的
        # `apple___apple_scab` —— 检索匹配的是前者。名字对不上会让"它其实命中了"
        # 判成失败（第一次跑 12 条全红就是这么来的）。
        expect=['apple_scab', 'apple_black_rot', 'apple_cedar_apple_rust', 'apple_healthy'],
        note='来源: 线上日志（问某作物的病害清单 → 允许命中该作物任一词条）',
        min_level='top1',
    ),
    EvalCase(
        question='🌽呢',
        expect_crop='玉米',
        note='来源: 线上日志（emoji 单字提问）→ 作物级：答这个作物的病害即可',
        min_level='top1',
    ),
    EvalCase(
        question='🍇呢',
        expect_crop='葡萄',
        note='来源: 线上日志（emoji 单字提问）→ 作物级',
        min_level='top1',
    ),

    # ── 直接从词条名派生的"点名问法"（底线：说了病名必须命中）──────────
    EvalCase(
        question='番茄晚疫病用什么药',
        expect=['tomato___late_blight'],
        note='来源: 词条锚点（点名 + 用药意图）',
        min_level='top1',
    ),
    EvalCase(
        question='葡萄黑腐病怎么防治',
        expect=['grape___black_rot'],
        note='来源: 词条锚点',
        min_level='top1',
    ),
    EvalCase(
        question='土豆早疫病的症状是什么',
        expect=['potato___early_blight'],
        note='来源: 词条锚点（口语"土豆"→ 马铃薯，靠 CROP_ALIASES）',
        min_level='top1',
    ),
    EvalCase(
        question='玉米锈病',
        expect=['corn___common_rust'],
        note='来源: 词条锚点（极短问法）',
        min_level='top1',
    ),

    # ── 带识别锚点：从识别页带病害来提问 ───────────────────────────────
    EvalCase(
        question='这个病用什么药？',
        expect=['tomato___late_blight'],
        note='来源: 线上日志（"这个病…"指代），锚点应置顶',
        pest_identifier='tomato___late_blight',
        min_level='top1',
    ),
    EvalCase(
        question='这张图片里的作物怎么了？',
        expect=['tomato___late_blight'],
        note='来源: 线上日志（带图提问 + 锚点）',
        pest_identifier='tomato___late_blight',
        min_level='top1',
    ),

    # ── 跨作物：问番茄不能答土豆（第 591 批）────────────────────────────
    EvalCase(
        question='番茄叶子背面长白毛，用什么药',
        expect=['tomato_late_blight'],
        forbid=['potato_late_blight'],
        note='来源: 词条锚点（番茄/马铃薯晚疫病同名，防止跨作物误答）',
    ),
    EvalCase(
        question='马铃薯叶子有褐色斑点还有轮纹',
        expect=['potato_early_blight', 'potato_late_blight'],
        forbid=['tomato_late_blight', 'tomato_early_blight'],
        note='来源: 词条锚点（同科两种病害 + 两个作物，最容易串）',
    ),


    # ── 第 601 批：知识库扩到 65 条后的口语别名（取自真实问法）──────────
    EvalCase(
        question='番茄缺钙脐腐',
        expect=['kb_nutrient_deficiency'],
        # 不用 forbid：细菌性斑点病排在第 2 是词面近邻（都含"番茄/腐"），
        # 只要**第一**是缺素就不是错误答案；forbid 留给"问番茄答土豆"那种跨作物错。
        note='来源: 线上真实问法（脐腐 → 缺素症；此前 top1 被细菌性斑点病抢走）',
        min_level='top1',
    ),
    EvalCase(
        question='大棚早上叶子全是水珠要不要通风',
        expect=['kb_leaf_wetness_dew', 'kb_greenhouse_climate'],
        note='来源: 线上真实问法（水珠 → 结露；此前 0 命中）',
    ),
    EvalCase(
        question='脐腐病',
        expect=['kb_nutrient_deficiency'],
        note='来源: 词条锚点（口语"脐腐病"）',
        min_level='top1',
    ),
    EvalCase(
        question='棚里闷热要不要放风',
        expect=['kb_greenhouse_climate'],
        note='来源: 词条锚点（放风 → 设施温湿度）',
        min_level='top1',
    ),

    # ── 口语/别名：不能因为用户没说学名就拒答 ──────────────────────────
    EvalCase(
        question='西红柿叶子背面长白毛',
        expect=['tomato___late_blight'],
        note='来源: 词条锚点（口语别名展开 + 症状描述）',
    ),
]

def norm_identifier(value: str) -> str:
    """标识归一（第 590 批）。

    同一个病害有两个写法：训练集/模型侧是 `tomato___late_blight`（三段），
    词条表 `english_identifier` 是 `tomato_late_blight`（一段）。
    评测不该因为这种写法差异判失败，所以统一压成单下划线比较。
    """
    text = (value or '').strip().lower()
    while '__' in text:
        text = text.replace('__', '_')
    return text


#: 判定阈值（`--strict` 用）。写死在模块里，避免"这次调低一点让它过"。
MIN_TOP1_RATE = 0.7
MIN_TOP3_RATE = 0.85
MAX_NO_HIT_RATE = 0.1


def evaluate(search_fn, *, top_k: int = 3) -> dict:
    """跑一遍评测集。

    `search_fn(question, pest_identifier=...)` 注入检索函数 —— 单测可以塞假实现，
    不必依赖库里的 38 条语料。

    返回 `{cases: [...], summary: {...}}`，每条 case 带 `level`（top1/top3/none）。
    """
    rows = []
    for case in EVAL_CASES:
        hits = search_fn(case.question, pest_identifier=case.pest_identifier) or []
        ids = [norm_identifier(getattr(h.pest, 'english_identifier', '')) for h in hits[:top_k]]
        expect = {norm_identifier(x) for x in case.expect}

        forbidden = {norm_identifier(x) for x in case.forbid}
        violated = [i for i in ids if i in forbidden]

        crops = [(getattr(h.pest, 'crop_type', '') or '') for h in hits[:top_k]]

        if not ids:
            level = 'none'
        elif case.expect_crop:
            if crops and crops[0] == case.expect_crop:
                level = 'top1'
            elif case.expect_crop in crops:
                level = 'top3'
            else:
                level = 'miss'
        elif ids[0] in expect:
            level = 'top1'
        elif any(i in expect for i in ids):
            level = 'top3'
        else:
            level = 'miss'

        rows.append({
            'question': case.question,
            'expect': case.expect,
            'expect_crop': case.expect_crop,
            'got': ids,
            'level': level,
            'violated': violated,
            'note': case.note,
            'pest_identifier': case.pest_identifier,
        })

    total = len(rows)
    top1 = sum(1 for r in rows if r['level'] == 'top1')
    top3 = sum(1 for r in rows if r['level'] in ('top1', 'top3'))
    none = sum(1 for r in rows if r['level'] == 'none')
    violations = sum(1 for r in rows if r['violated'])

    summary = {
        'total': total,
        'top1': top1,
        'top3': top3,
        'none': none,
        'miss': total - top3 - none,
        'top1_rate': round(top1 / total, 4) if total else 0.0,
        'top3_rate': round(top3 / total, 4) if total else 0.0,
        'no_hit_rate': round(none / total, 4) if total else 0.0,
        'violations': violations,
    }
    return {'cases': rows, 'summary': summary}


def failures(result: dict) -> list[dict]:
    """没达到用例要求的行（用于 CLI 打印与 `--strict`）。"""
    out = []
    for row, case in zip(result['cases'], EVAL_CASES, strict=False):
        level = row['level']
        ok = (
            (case.min_level == 'top1' and level == 'top1')
            or (case.min_level == 'top3' and level in ('top1', 'top3'))
            or (case.min_level == 'none' and level == 'none')
        )
        if row.get('violated'):
            ok = False
        if not ok:
            out.append({**row, 'min_level': case.min_level})
    return out
