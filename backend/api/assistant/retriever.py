"""知识检索（第 193 批，K5）。

## 为什么先做关键词检索，而不是向量检索

38 条语料这个规模，向量检索**没有收益**：
  · 关键词/别名检索在"问某个已知病害"时准确率就是 100%（词条名精确命中）；
  · 向量要引入 embedding 模型（CPU 上 1~2 GB 依赖 + 推理延迟），换来的只是
    "同义改写"的召回 —— 而那类问题（"我的番茄叶子卷了"）需要的是**更厚的语料**，
    不是更花的检索。

所以 `search()` 的签名先定死，v2 换实现时调用方不用改（框架文档 P6）。

## 打分口径（可解释、可调）

每条命中给出 `score` 与 `why`，`why` 直接写"靠什么命中的"（词条名/别名/作物/正文），
这样"为什么答的是这一条"在日志里能复盘 —— 而不是一个无法解释的浮点数。

分数刻意做成**整数加权**而不是 TF-IDF：38 条语料里，可调权重比统计模型更实用，
且不会被长文本（化学防治 353 字）带偏。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import CropHealthProfile, PestInfo

#: 查询里的虚词/疑问词 —— 去掉后剩下的才是"实体词"
STOPWORDS = {
    '的', '了', '是', '在', '有', '和', '与', '及', '这', '那', '个', '我', '你', '他',
    '怎么', '怎样', '如何', '什么', '哪些', '哪个', '为什么', '多少', '多久', '几天',
    '请问', '一下', '可以', '能否', '需要', '应该', '要不要', '吗', '呢', '啊', '吧',
    '病', '病害', '虫子', '虫害', '这个', '这种', '我的', '我家',
}

#: 意图词 → 提示（用来告诉模型"用户到底想问哪一类"，影响提示词里的侧重）
INTENT_HINTS = {
    '症状': ('symptom', ('症状', '什么样', '长什么样', '表现', '识别', '怎么看', '斑', '霉', '枯')),
    '用药': ('chemical', ('打药', '用药', '喷什么', '什么药', '药剂', '农药', '防治', '治', '喷施', '浓度', '稀释')),
    '规律': ('occurrence', ('为什么', '原因', '发病', '规律', '条件', '什么时候', '天气', '温湿度')),
    '预防': ('prevention', ('预防', '防止', '避免', '提前', '防住', '怎么防')),
    '管理': ('care', ('管理', '栽培', '养护', '种植', '施肥', '浇水', '修剪')),
}

#: 症状类提问的特征词（第 599 批）。
#:
#: 用户描述"褐色斑点 / 背面白霉 / 轮纹"时，是在**报病情**，不是问"健康作物长什么样"。
#: 健康词条（`*_healthy`）的正文里天然充满"叶片、生长、无病斑"这类词，很容易被
#: 症状词蹭到高分 —— 实测「马铃薯叶子有褐色斑点还有轮纹」一度把「健康马铃薯」排到第 1。
SYMPTOM_HINTS = (
    '斑点', '病斑', '轮纹', '霉层', '霉状', '白毛', '腐烂', '枯', '萎蔫', '卷曲',
    '发黄', '黄化', '水渍', '穿孔', '疮痂', '锈', '粉状', '坏死', '畸形',
)

#: 健康词条在"症状类提问"下的降权分值（足以让它掉出第一梯队，但作物级提问不受影响）
HEALTHY_SYMPTOM_PENALTY = 25

#: 跨作物降权分值（第 591 批）。
#:
#: 取值依据：作物命中本身只加 4~6 分，词条名命中加 10+ 分/处；罚 8 分足以让
#: "同名不同作物"的条目掉到同作物条目之后，又不至于把只靠症状命中的正确条目
#: 全部归零（那类条目通常 1~8 分，所以降权后仍可能 >0，只是排在后面）。
CROSS_CROP_PENALTY = 8

#: 病害口语别名 —— 农户不会说学名，说的是"叶子烂了""长白毛"。
#:
#: 第 360 批：`no_source` 榜里最常见的就是这类问题 —— 词条叫「番茄晚疫病」，
#: 用户问的是「番茄叶子背面长白毛」。作物别名有表，**病害这一层一直是空的**。
#:
#: ⚠️ 只放**指向明确**的口语说法；"叶子黄了"这种能对应十几个病害的，放进来只会
#: 把错误词条顶到前面，宁可不收。
#: 第 444 批：作物 emoji → 作物名。
#:
#: 线上真实反馈：用户只发了一个 🍎，系统答"资料里没有收录苹果的任何病害" ——
#: 而词库里其实有 4 条苹果词条（实测 search('🍎')=0、search('苹果')=4）。
#: 原因纯是**字面匹配**：emoji 不是文本 token，检索命中 0 条 → 走 `no_source`
#: 降级 → 那句"没收录"的结论就不成立了。
#:
#: 所以检索前先把 emoji 换成作物名（不改用户原话，原话仍会带给模型）。
EMOJI_CROPS = {
    '🍎': '苹果', '🍏': '苹果', '🍐': '梨', '🍑': '桃', '🍒': '樱桃',
    '🍅': '番茄', '🥔': '马铃薯', '🍓': '草莓', '🍇': '葡萄', '🍊': '柑橘',
    '🍋': '柠檬', '🍌': '香蕉', '🍉': '西瓜', '🍈': '甜瓜', '🥒': '黄瓜',
    '🌽': '玉米', '🥕': '胡萝卜', '🌶': '辣椒', '🍆': '茄子', '🥬': '白菜',
    '🌾': '水稻', '🫘': '大豆', '🥜': '花生', '🧄': '大蒜', '🧅': '洋葱',
}


def expand_emoji(text: str) -> str:
    """把 emoji 换成作物名；已经是文字或没有 emoji 时原样返回。"""
    out = text or ''
    for emoji, crop in EMOJI_CROPS.items():
        if emoji in out and crop not in out:
            out = out.replace(emoji, f'{crop} ')
    return out.strip()


DISEASE_ALIASES = {
    # 番茄晚疫病
    '白毛': '晚疫病', '白色霉层': '晚疫病', '水渍状': '晚疫病', '黑褐色条斑': '晚疫病',
    # 番茄早疫病
    '同心轮纹': '早疫病', '轮纹斑': '早疫病',
    # 白粉病
    '白粉': '白粉病', '一层白霜': '白粉病', '像撒了面粉': '白粉病',
    # 霜霉病
    '霜霉': '霜霉病', '叶背发霉': '霜霉病',
    # 灰霉病
    '灰霉': '灰霉病', '烂花': '灰霉病', '烂果长灰毛': '灰霉病',
    # 根腐 / 枯萎
    '烂根': '根腐', '茎基腐烂': '根腐',
    '萎蔫': '枯萎病', '整株打蔫': '枯萎病',
    # 病毒类
    '花叶': '花叶病毒', '卷叶': '卷叶病毒', '叶片卷曲': '卷叶病毒', '畸形果': '病毒病',
    # 炭疽
    '炭疽': '炭疽病', '凹陷病斑': '炭疽病',
    # 锈病
    '黄粉': '锈病', '叶片有粉末': '锈病',
    # 虫害：别名要指向**词条名里真实存在的片段**（'二斑叶螨' 才能命中「番茄二斑叶螨」）
    '红蜘蛛': '二斑叶螨', '叶螨': '二斑叶螨', '叶子背面有网': '二斑叶螨',
    # ── 第 601 批：知识库扩到 65 条后补的口语别名 ─────────────────────
    # 判据同前：**指向明确**才收。"叶子黄了"这种能对应十几种问题的仍然不收。
    # 缺素（词条名「蔬菜缺素症…」）
    '脐腐': '缺素症', '烂脐': '缺素症', '脐部腐烂': '缺素症',
    '缺钙': '缺素症', '缺镁': '缺素症', '缺硼': '缺素症', '缺铁': '缺素症',
    '黄叶脉绿': '缺素症', '叶脉间失绿': '缺素症',
    # 叶面湿润 / 结露（词条名「天气结露与病害发生…」）
    '水珠': '结露', '水膜': '结露', '露水': '结露', '结露': '结露',
    '叶面有水': '结露', '叶子全是水': '结露', '潮湿不干': '结露',
    # 生理性伤害（词条名「日灼与高温萎蔫」「肥害与药害」）
    '日灼': '日灼', '晒伤': '日灼', '果实烫伤': '日灼', '高温萎蔫': '高温萎蔫',
    '肥害': '肥害', '烧根': '肥害', '烧苗': '肥害',
    '药害': '药害', '打药烧叶': '药害',
    # 设施环境 / 嫁接 / 采后 / 品种（词条名里都含这些片段）
    '闷棚': '设施蔬菜温湿度', '放风': '设施蔬菜温湿度', '棚里太湿': '设施蔬菜温湿度',
    '嫁接': '嫁接育苗', '砧木': '嫁接育苗',
    '保鲜': '采后贮藏', '贮藏': '采后贮藏', '冷库': '采后贮藏',
    '抗病品种': '品种抗病性',
    # 虫害补充（词条名「烟粉虱」「蓟马」「地下害虫」「根结线虫」）
    '白粉虱': '烟粉虱', '粉虱': '烟粉虱',
    '小黑虫': '蓟马', '花里的小虫': '蓟马',
    '蛴螬': '地下害虫', '蝼蛄': '地下害虫', '地老虎': '地下害虫', '金针虫': '地下害虫',
    '线虫': '根结线虫', '根结': '根结线虫', '根上长疙瘩': '根结线虫',
}

#: 作物别名 —— 用户口语与库中 `crop_type` 不一致时靠它兜住
CROP_ALIASES = {
    '西红柿': '番茄', '圣女果': '番茄', '小番茄': '番茄',
    '土豆': '马铃薯', '洋芋': '马铃薯',
    '辣子': '甜椒', '青椒': '甜椒', '菜椒': '甜椒', '灯笼椒': '甜椒', '辣椒': '甜椒',
    '苞米': '玉米', '棒子': '玉米',
    '提子': '葡萄',
    '柑子': '柑橘', '橘子': '柑橘', '橙子': '柑橘', '柚子': '柑橘',
    '地瓜': '马铃薯',
}


@dataclass
class Hit:
    """一条命中。`pest` 一定有；`profile` 只在健康词条上有。"""

    pest: PestInfo
    score: int = 0
    why: str = ''
    matched_terms: list[str] = field(default_factory=list)
    profile: CropHealthProfile | None = None
    is_healthy: bool = False


def _tokens(text: str) -> list[str]:
    """把查询切成候选词：中文按 2~4 字滑窗 + 英数词，去掉虚词。

    不做分词器依赖（jieba 会再加一个包），滑窗对这个规模够用：
    "番茄晚疫病怎么打药" → 番茄/茄晚/晚疫/疫病/怎么/打药 …
    其中"番茄""晚疫"能命中词条，"怎么"被虚词表去掉。
    """
    text = (text or '').strip().lower()
    if not text:
        return []
    tokens: list[str] = []
    # 英数串整体保留
    tokens += re.findall(r'[a-z0-9_]{2,}', text)
    # 中文连续段做 2~4 字滑窗
    for run in re.findall(r'[\u4e00-\u9fff]{2,}', text):
        for size in (2, 3, 4):
            for i in range(0, len(run) - size + 1):
                tokens.append(run[i:i + size])
    seen, result = set(), []
    for token in tokens:
        if token in STOPWORDS or token in seen:
            continue
        seen.add(token)
        result.append(token)
    return result


def detect_intents(question: str) -> list[str]:
    """意图识别（第 591 批：**多标签**）。

    原来只返回第一个命中的意图，于是"晚疫病用什么药、怎么预防"只会走 `chemical`，
    预防那半句被丢掉 —— 提示词的侧重与上下文裁剪都只按一个意图来。

    现在返回**全部命中**的意图（顺序 = `INTENT_HINTS` 的声明顺序，稳定可测）；
    一条都没命中时返回 `['general']`（调用方不必判空）。

    ⚠️ 顺序有意义：`orchestrator` 用第一个生成会话标题，
       所以首个命中项必须保持原有语义（声明序：用药 > 症状 > 规律 > 预防 > 管理）。
    """
    text = (question or '')
    found = []
    for _label, (code, keywords) in INTENT_HINTS.items():
        if any(word in text for word in keywords) and code not in found:
            found.append(code)
    return found or ['general']


def detect_intent(question: str) -> str:
    """单意图（兼容旧调用点）：取 `detect_intents` 的第一个。"""
    return detect_intents(question)[0]


def normalize_crops(question: str) -> list[str]:
    """查询里提到的作物（含别名归一）。"""
    text = (question or '')
    found = []
    for alias, canonical in CROP_ALIASES.items():
        if alias in text and canonical not in found:
            found.append(canonical)
    for crop in PestInfo.objects.values_list('crop_type', flat=True).distinct():
        if crop and crop in text and crop not in found:
            found.append(crop)
    return found


#: 作物级提问里允许出现的"废话"（去掉作物名之后剩下的部分）
_CROP_ONLY_NOISE = (
    '呢', '的', '吗', '吧', '啊', '呀', '有哪些', '有什么', '什么病', '什么病害', '有哪些病',
    '病害', '疾病', '怎么', '怎么办', '如何', '防治', '介绍', '说说', '讲讲', '一下',
    '都', '呢', '？', '?', '。', '.', '，', ',', '、', '！', '!',
)


def is_crop_only(question: str) -> list[str]:
    """判断是不是"只报了作物"的提问（第 592 批），返回命中的作物列表。

    真实提问里有 `🌽呢` / `🍇呢` / `番茄呢` 这种 —— 用户没说问什么，只说作物。
    原来靠滑窗随便撞到该作物的某条词条（实测 `🌽呢` 命中灰斑病），
    答出来像"随口挑了一条"。

    判据：展开 emoji 与别名后，把作物名与常见虚词都抹掉，若**剩不下有意义的字**
    （≤1 个字），就当作物级提问 —— 此时应当返回**该作物的全部词条**，
    让模型能回答"这个作物有哪些常见病害"。
    """
    text = expand_emoji((question or '').strip())
    crops = normalize_crops(text)
    if not crops:
        return []

    rest = text
    for crop in crops:
        rest = rest.replace(crop, ' ')
    for alias, canonical in CROP_ALIASES.items():
        if canonical in crops:
            rest = rest.replace(alias, ' ')
    for word in _CROP_ONLY_NOISE:
        rest = rest.replace(word, ' ')
    rest = rest.strip(' \t\r\n·，,。.？?！!、')

    return crops if len(rest) <= 1 else []


def _popularity_map() -> dict:
    """词条热度：按站内识别次数（第 592 批）。

    作物级提问要"先讲最常见的"，但 38 条语料没有标注常见度 ——
    站内识别记录是唯一客观信号（与「热门病害」榜同一口径）。
    查不到记录的词条热度为 0，按 id 兜底，结果稳定可复现。
    2 分钟缓存：同一进程里连续提问不必重复聚合。
    """
    from django.core.cache import cache
    from django.db.models import Count

    from ..models import DetectionHistory

    cached = cache.get('assistant_pest_popularity')
    if cached is not None:
        return cached

    rows = (
        DetectionHistory.objects.exclude(pest_info__isnull=True)
        .values('pest_info_id')
        .annotate(n=Count('id'))
    )
    mapping = {row['pest_info_id']: row['n'] for row in rows}
    cache.set('assistant_pest_popularity', mapping, 120)
    return mapping


def search(question: str, *, pest_identifier: str = '', top_k: int = 5) -> list[Hit]:
    """检索最相关的词条。

    参数 `pest_identifier` 是"识别结果直接带过来的病害"（如 `tomato___late_blight`）——
    命中时**直接置顶**，因为那是模型刚判定的结果，比任何文本匹配都确定。
    """
    question = (question or '').strip()

    # 第 444 批：emoji → 作物名（用户常只发一个 🍎/🍅，字面匹配会命中 0 条，
    # 于是被当成"未收录"降级）。只影响检索用的问题，用户原话仍原样带给模型。
    question = expand_emoji(question)

    # 第 360 批：把口语说法展开成学名再检索。
    # 例：用户问「番茄叶子背面长白毛」，原句里没有"晚疫病"三个字；
    # 展开后追加「晚疫病」三字，让既有的词条名匹配直接命中 —— 不动打分逻辑。
    for slang, canonical in DISEASE_ALIASES.items():
        if slang in question and canonical not in question:
            question = f'{question} {canonical}'
            break  # 只展开一个，避免多个口语词把词条挤成一堆

    tokens = _tokens(question)
    crops = normalize_crops(question)
    symptom_query = any(hint in question for hint in SYMPTOM_HINTS)

    # 第 592 批：只报了作物（🌽呢 / 番茄呢）→ 返回该作物全部词条，
    # 按站内识别热度排序。这种提问没有"目标病害"，任何单一词条都是瞎猜。
    crop_only = is_crop_only(question)
    if crop_only:
        popularity = _popularity_map()
        pool = [
            p for p in PestInfo.objects.filter(crop_type__in=crop_only)
        ]
        pool.sort(key=lambda p: (-popularity.get(p.pk, 0), p.pk))
        return [
            Hit(pest=p, score=20 - index, why='作物级提问（按站内识别热度排序）',
                matched_terms=[p.crop_type],
                is_healthy=(p.english_identifier or '').endswith('_healthy'))
            for index, p in enumerate(pool[:max(1, top_k)])
        ]

    # 识别结果直连：优先级最高
    anchor: PestInfo | None = None
    if pest_identifier:
        from ..pest_lookup import find_pest_info
        anchor, _strategy = find_pest_info(pest_identifier)
        if anchor is None:
            anchor = PestInfo.objects.filter(english_identifier=pest_identifier).first()

    hits: list[Hit] = []
    for pest in PestInfo.objects.all():
        score, why, matched = 0, [], []

        if anchor is not None and pest.pk == anchor.pk:
            score += 100
            why.append('识别结果直连')

        name = pest.name or ''

        # 第 367 批：**词条名完整出现在问题里** → 强加分。
        # 基线里「番茄叶片上有白色霉层」被「番茄晚疫病」压过「番茄叶霉病」，
        # 但用户如果直接说"番茄叶霉病"，那就是确定信号，不该被症状词翻盘。
        if name and name in question:
            score += 60
            why.append(f'词条名完整命中（{name}）')
            matched.append(name)

        name_hit = [t for t in tokens if t in name]
        if name_hit:
            score += 10 * len(name_hit) + len(max(name_hit, key=len))
            why.append(f'词条名命中（{"/".join(name_hit[:3])}）')
            matched += name_hit

        # 第 197 批：英文名也要能命中。
        # ⚠️ 这条是补出来的**真缺陷** —— 原来是"只匹配中文名 + english_identifier"，
        #    于是英文界面下用户打 `tomato late blight` 命中 0 条，助手一律回
        #    "not covered by our entries"（实测）。而英文用户不会去打中文病名。
        #    权重比中文名略低：中文名是主语言，且英文名里常含作物词（tomato），
        #    单靠作物就能命中的条目不该压过真正的目标条目。
        name_en = pest.name_en or ''
        if name_en:
            en_tokens = [t for t in tokens if len(t) >= 3 and t in name_en.lower()]
            if en_tokens:
                score += 8 * len(en_tokens) + len(max(en_tokens, key=len))
                why.append(f'英文名命中（{"/".join(en_tokens[:3])}）')
                matched += en_tokens

        if pest.english_identifier and pest.english_identifier.lower() in question.lower():
            score += 30
            why.append('英文标识符命中')
            matched.append(pest.english_identifier)

        if pest.crop_type and pest.crop_type in question:
            score += 6
            why.append(f'作物命中（{pest.crop_type}）')
            matched.append(pest.crop_type)
        elif pest.crop_type and pest.crop_type in crops:
            score += 4
            why.append(f'作物（别名）命中（{pest.crop_type}）')
        # 英文作物名同理（`tomato late blight` 里的 tomato）
        crop_en = (pest.crop_type_en or '').lower()
        if crop_en and len(crop_en) >= 3 and crop_en in question.lower():
            score += 6
            why.append(f'英文作物命中（{pest.crop_type_en}）')
            matched.append(pest.crop_type_en)

        # 正文命中：只做弱加权。长字段（化学防治 353 字）靠长度刷分是不对的，
        # 所以每个命中的词最多贡献 2 分，且整个正文字段封顶 8 分。
        body_score = 0
        for token in tokens:
            if len(token) < 2:
                continue
            if token in (pest.symptoms or ''):
                body_score += 1
                matched.append(token)
            if token in (pest.description or ''):
                body_score += 1
                matched.append(token)
            if body_score >= 8:
                break
        if body_score:
            score += body_score
            why.append(f'正文命中（{body_score} 处）')

        # ── 跨作物降权（第 591 批）──────────────────────────────────────
        # 问题里明确提到作物时，指向**别的作物**的词条要压下去：
        # 「番茄晚疫病用什么药」曾把「马铃薯晚疫病」顶到第 2 —— 用户看到的是
        # "问番茄、答土豆"。锚点（识别结果直连）不降权：那是模型刚判定的结果。
        if crops and pest.crop_type and pest.crop_type not in crops and pest is not anchor:
            score -= CROSS_CROP_PENALTY
            if score > 0:
                why.append('跨作物降权（问题提到' + '、'.join(crops) + '）')

        # ── 健康词条降权（第 599 批）──────────────────────────────────
        # 只针对"报症状"的提问；"怎么栽培 / 健康草莓要注意什么"这类不该受影响，
        # 所以判据是问题里是否出现症状词，而不是词条本身是不是 healthy。
        is_healthy_entry = (pest.english_identifier or '').endswith('_healthy')
        if is_healthy_entry and symptom_query and pest is not anchor:
            score -= HEALTHY_SYMPTOM_PENALTY
            if score > 0:
                why.append('健康词条降权（问题是报症状）')

        if score <= 0:
            continue
        hits.append(Hit(pest=pest, score=score, why='；'.join(why),
                        matched_terms=list(dict.fromkeys(matched)),
                        is_healthy=(pest.english_identifier or '').endswith('_healthy')))

    hits.sort(key=lambda h: (-h.score, h.pest.id))

    # ── 弱命中过滤（第 193 批实测后补）─────────────────────────────────────
    # 问题：「这个病用什么药？」配识别锚点时，除了锚点（score=100）还会捞出
    #       score=1 的"路人词条"（正文里恰好含"用药"两个字）。这些条目会：
    #         · 污染上下文（模型看到 4 条不相关词条，可能答错方向）；
    #         · 污染降级文本（没 AI 时用户会看到一堆无关病害的档案）。
    # 判据：保留锚点；其余条目要求 score ≥ 阈值的下限，且不低于最高分非锚点的 1/3。
    #       阈值取相对值而不是绝对值 —— 不同问法的分数尺度差很多
    #       （"番茄晚疫病怎么打药" 最高 104，"我的西红柿叶子卷了" 最高才 4）。
    floor = max(4, int(max((h.score for h in hits if h.score < 100), default=0) / 3))
    hits = [h for h in hits if h.score >= 100 or h.score >= floor][:max(1, top_k)]

    # 健康词条：把栽培档案一起带出来（助手要能回答"健康番茄该怎么管"）
    ids = [hit.pest.pk for hit in hits if hit.is_healthy]
    if ids:
        profiles = {p.pest_id: p for p in CropHealthProfile.objects.filter(pest_id__in=ids)}
        for hit in hits:
            if hit.is_healthy:
                hit.profile = profiles.get(hit.pest.pk)
    return hits
