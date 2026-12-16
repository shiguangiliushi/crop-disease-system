"""助手质量看板（第 228 批）—— 把"都落库了、但没人看"的数据聚合成一页。

    GET /api/admin/assistant/stats/?days=14

## 为什么要它

第 193–212 批把整套可观测字段都记下来了：`degraded` / `degrade_reason` /
`latency_ms` / `usage`（token）/ `verdict` / `feedback_note` / `prompt_version`。
但这些字段**没有任何界面在读** —— 出了"助手最近答得不好"这种问题时，只能进
Django admin 一条条翻。看板回答的是四个一直没人能回答的问题：

  1. **降级率多少**？（`no_source` 是不是在涨）
  2. **哪类问题答不上来**？（`no_source` 的原始问题 Top 榜 = 知识库缺口清单）
  3. **用户说"没用"时在说什么**？（`verdict='useless'` 的 note —— 最有价值的信号）
  4. **成本与延迟什么水位**？（日均 token / 平均延迟）

## 口径（写给后来改的人）

  · 时间窗按**消息创建时间**过滤，不是会话创建时间 —— 一个会话可能跨好几天；
  · `degraded_rate` 的分母是**回答数**（不是问题数）：流式空行已被排除，
    "问答各一条"的实现决定了这两个数在正常情况下相等，但分母取回答更诚实；
  · **`no_source` 的"问题"取该条回答前最近的一条用户消息**（同一会话内按 id 找），
    而不是"会话标题"—— 一个会话里前面几问答得上、第 4 问才无来源，标题会误导；
  · 榜单对问题做**空白归一**后聚合（"番茄 晚疫病"与"番茄晚疫病"算一条），
    但显示用的是最近一次的原样文本。

**仅全权管理员**（`is_full_admin`，与系统健康 / 操作日志同一档）：
里面既有别人的提问原文，也有模型成本，属于管理端内部信息。
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db.models import Avg, Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import permissions, status
from drf_spectacular.types import OpenApiTypes  # 第 389 批
from drf_spectacular.utils import OpenApiResponse, extend_schema  # 第 389 批：OpenAPI 标注
from rest_framework.response import Response
from rest_framework.views import APIView

from .capabilities import is_full_admin
from .models import PestInfo
from .models_assistant import AssistantMessage
from .models_assistant_ops import OpsAssistantTurn  # 第 458 批：问答明细

logger = logging.getLogger(__name__)

#: 时间窗上限（再长就把整库扫一遍了）
MAX_DAYS = 90
DEFAULT_DAYS = 14
#: 缺口榜单扫描多少条最近的 no_source（只影响榜单，不影响上面的统计）
GAP_SCAN_LIMIT = 200
#: 榜单显示几条
GAP_TOP = 10
#: "用户说没用"最多列几条
USELESS_LIMIT = 20
#: 引用统计最多扫多少条回答（防止一次请求把整库 citations 读进内存）
CITATION_SCAN_LIMIT = 2000


def _days_from(request) -> int:
    """解析 `?days=`：非法值一律回落默认（与其它管理端列表"非法筛选忽略"一致）。"""
    try:
        days = int(request.query_params.get('days', DEFAULT_DAYS))
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return max(1, min(MAX_DAYS, days))


def _normalize(text: str) -> str:
    """空白归一（"番茄  晚疫病 " → "番茄 晚疫病"）"""
    return ' '.join((text or '').split()).strip()


def _questions_before(answers) -> dict[int, str]:
    """给一批助手消息各找"上一条用户消息"（**一次查询**，不 N+1）。

    为什么按 id 而不是按时间：消息是同一个事务里顺序写入的，id 顺序就是对话顺序，
    而时间戳在 SQLite 上可能同一秒（`auto_now_add` 精度不够分先后）。
    """
    session_ids = {answer.session_id for answer in answers}
    rows = list(
        AssistantMessage.objects
        .filter(session_id__in=session_ids, role='user')
        .order_by('session_id', 'id')
        .values_list('id', 'session_id', 'content')
    )
    by_session: dict[int, list[tuple[int, str]]] = {}
    for message_id, session_id, content in rows:
        by_session.setdefault(session_id, []).append((message_id, content))

    result: dict[int, str] = {}
    for answer in answers:
        picked = ''
        for message_id, content in by_session.get(answer.session_id, []):
            if message_id >= answer.id:
                break
            picked = content
        result[answer.id] = picked
    return result


def _quality_metrics(answers, *, limit: int = CITATION_SCAN_LIMIT) -> dict:
    """引用支撑率 / 剂量缺失率 / 低分检索率（第 594 批）。

    ## 为什么需要它们

    看板原来只有"降级率 / 缺口 / 没用率 / 延迟"，回答的质量**结构**没人量：
      · 有引用，但正文根本没用到 —— 提示词要求"标序号"，模型可能标了却没用；
      · 涉及用药却没写安全间隔期 —— 第 593 批已能自动补提醒，但要能统计频率；
      · 最高检索分很低（< 10）却照样生成 —— 这类回答最可能是"勉强凑"的。

    ## 口径

      · `citation_used_rate` = 正文真正用到引用的回答 / **有引用的回答**；
        降级文本（档案原文）不算 —— 它本来就没有 `【n】` 标记；
      · `dosage_missing_rate` = 触发过用药提醒的回答 / 非降级回答；
      · `low_score_rate` = 最高检索分 < 10 的回答 / 有检索诊断的回答
        （第 594 批之前的消息没有 `usage.retrieval`，不计入分母，避免把历史数据当低分）。
    """
    rows = list(answers.values('citations', 'usage', 'degraded')[:limit])

    with_citations = 0
    citation_used = 0
    dosage_missing = 0
    low_score = 0
    diagnostic_rows = 0
    non_degraded = 0

    for row in rows:
        usage = row.get('usage') or {}
        citations = row.get('citations') or []
        if not row.get('degraded'):
            non_degraded += 1
            if usage.get('dosage_missing'):
                dosage_missing += 1
        # 第 595 批：**降级回答不进引用统计**。
        # 线上实测：24 条"有引用"里 11 条是 `llm_error` 兜底文本
        # （"（AI 助手暂时不可用：…）"），它们带着候选来源但没有正文可引用，
        # 于是"引用支撑率 54%"看起来像"模型一半不引用"，其实是分母错了。
        if citations and not row.get('degraded'):
            with_citations += 1
            if usage.get('citation_marked'):
                citation_used += 1
        retrieval = usage.get('retrieval') or {}
        if retrieval:
            diagnostic_rows += 1
            if int(retrieval.get('top_score', 0) or 0) < 10:
                low_score += 1

    return {
        'citation_answers': with_citations,
        'citation_used': citation_used,
        'citation_used_rate': round(citation_used / with_citations, 4) if with_citations else 0.0,
        'dosage_missing': dosage_missing,
        'dosage_missing_rate': round(dosage_missing / non_degraded, 4) if non_degraded else 0.0,
        'low_score': low_score,
        'low_score_rate': round(low_score / diagnostic_rows, 4) if diagnostic_rows else 0.0,
        'diagnostic_rows': diagnostic_rows,
    }


def _token_totals(answers) -> dict:
    """token 用量合计。

    先走数据库聚合（SQLite / PostgreSQL 都支持 JSONField 的键路径聚合）；
    个别环境不支持键路径 `Sum` 时退化为 Python 累加 —— 看板是只读页，
    宁可慢一点也不要 500。
    """
    try:
        row = answers.aggregate(
            prompt=Sum('usage__prompt_tokens'),
            completion=Sum('usage__completion_tokens'),
        )
        return {'prompt': int(row['prompt'] or 0), 'completion': int(row['completion'] or 0)}
    except Exception:  # noqa: BLE001 —— 见 docstring：不支持的库退化成 Python
        logger.info('助手看板：JSON 聚合不可用，改用 Python 累加')
        prompt = completion = 0
        for usage in answers.values_list('usage', flat=True):
            if isinstance(usage, dict):
                prompt += int(usage.get('prompt_tokens') or 0)
                completion += int(usage.get('completion_tokens') or 0)
        return {'prompt': prompt, 'completion': completion}


def _trend(questions, answers, days: int, today) -> list[dict]:
    """按天趋势（含没有数据的空白日 —— 前端要画连续折线，缺日会连成直线）。

    ⚠️ `today` 必须是**本地日期**（`timezone.localdate()`），不是 `timezone.now().date()`。
    第 233 批修过这个 bug：`TruncDate('created_at')` 按 `TIME_ZONE`（Asia/Shanghai）
    切成**本地日期**，而窗口末端原来取的是 UTC 日期 —— 本地时间 00:30 时两者差一天，
    刚问的问题落在"明天"那一桶里，`trend[-1]` 变成 0（`test_trend_fills_every_day` 在
    跨零点的那次全量测试里就红了）。
    """
    def _by_day(queryset):
        """按日聚合成 `{本地日期: 条数}`，供下面按窗口逐日取值。

        `TruncDate` 按 `TIME_ZONE` 切片而非 UTC，所以拿到的 key 必须与
        `today`（`timezone.localdate()`）同一把尺子，否则跨零点会错一天。
        """
        rows = (
            queryset.annotate(day=TruncDate('created_at'))
            .values('day').annotate(n=Count('id'))
        )
        return {row['day']: row['n'] for row in rows}

    questions_by_day = _by_day(questions)
    degraded_by_day = _by_day(answers.filter(degraded=True))
    no_source_by_day = _by_day(answers.filter(degrade_reason='no_source'))

    trend = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        trend.append({
            'date': day.isoformat(),
            'questions': questions_by_day.get(day, 0),
            'degraded': degraded_by_day.get(day, 0),
            'no_source': no_source_by_day.get(day, 0),
        })
    return trend


#: 缺口问题里出现频率高、但**不是病害名**的词 —— 聚类时要排除，否则会建议"怎么""叶子"
_GAP_NOISE = {
    '怎么', '怎样', '如何', '什么', '哪些', '可以', '需要', '应该', '要不要',
    '这个', '这种', '一下', '请问', '我的', '我家', '现在', '还有', '就是',
    '叶子', '叶片', '果实', '根部', '植株', '问题', '方法', '情况', '治疗', '防治',
}

#: 片段里只要含这些字，就说明它是疑问/虚词组合，不能当词条主题
_GAP_NOISE_CHARS = (
    '怎么', '怎样', '如何', '什么', '哪些', '吗', '呢', '怎么办', '了怎', '么治', '么办',
    # 第 372 批：代词/空指 —— 用户从识别结果页进来常问「这个病用什么药」，
    # 这类问题里的"这个病"没有实体信息，聚成词条建议毫无意义。
    '这个病', '这个虫', '什么药', '用什么', '该用', '咋办', '咋整', '一种病',
)


def _suggested_entries(gaps: list[dict]) -> list[dict]:
    """把"答不上来的问题"聚成**待补词条建议**（第 364 批）。

    ## 为什么需要它

    `_gap_questions` 给的是"原问题 + 次数"，管理员看完仍然不知道该做什么：
    是补一条"番茄黄化曲叶病毒"词条，还是给现有词条加一段症状描述？

    这里做**关键词聚类**：把每个问题切成 2~4 字中文片段（不引分词库，
    38 条语料规模下手写 n-gram 足够），统计高频片段，再把含该片段的问题归成一组。

    输出每项：`keyword`（建议补的词条/段落主题）、`count`、`examples`（原问题，最多 3 条）。
    """
    from collections import Counter as _Counter

    counter: _Counter = _Counter()
    for gap in gaps:
        question = gap.get('question') or ''
        # 只取中文片段，丢掉数字/标点/英文
        chars = ''.join(ch for ch in question if '\u4e00' <= ch <= '\u9fff')
        for size in (4, 3, 2):
            for start in range(0, max(0, len(chars) - size + 1)):
                piece = chars[start:start + size]
                if piece in _GAP_NOISE:
                    continue
                if any(bad in piece for bad in _GAP_NOISE_CHARS):
                    continue
                # 第 372 批：**必须以病/虫/症状词结尾**才算候选主题。
                # 否则会产出「个病用什」这种由"这个病用什么"切出来的垃圾片段。
                if not piece.endswith(('病', '虫', '螨', '霉', '斑', '腐', '锈', '疫', '萎', '枯', '化')):
                    continue
                # 第 372 批：含代词/疑问字的一律不要 —— 「个病」「这病」不是词条主题。
                if any(bad in piece for bad in ('这', '那', '个', '用', '什', '么', '吗', '呢', '我', '你', '的')):
                    continue
                counter[piece] += max(1, gap.get('count') or 1)

    # 只保留"看起来像病害/症状"的片段：长度 ≥2 且出现 ≥2 次
    candidates = [(kw, n) for kw, n in counter.most_common(60) if len(kw) >= 2 and n >= 2]

    # 去重：短片段若被长片段包含且频次接近，只留长的（"晚疫" vs "晚疫病"）
    picked: list[tuple[str, int]] = []
    for kw, n in candidates:
        if any(kw in longer and n <= longer_n for longer, longer_n in picked):
            continue
        picked.append((kw, n))
        if len(picked) >= 8:
            break

    # ③ 同一批问题会被滑窗切出多个重叠片段（"番茄黄化"/"茄黄化曲"/"黄化曲叶"）。
    #    按"命中的问题集合"去重，同一组问题只留**最长**的那个片段当主题。
    by_examples: dict[tuple, dict] = {}
    for keyword, count in picked:
        examples = [g['question'] for g in gaps if keyword in (g.get('question') or '')][:3]
        if not examples:
            continue
        signature = tuple(sorted(examples))
        current = by_examples.get(signature)
        if current is None or len(keyword) > len(current['keyword']):
            by_examples[signature] = {'keyword': keyword, 'count': count, 'examples': examples}

    return list(by_examples.values())


def _gap_questions(answers) -> list[dict]:
    """知识库缺口：`no_source` 回答对应的原始问题（归一后按次数排序）。"""
    recent = list(answers.order_by('-id')[:GAP_SCAN_LIMIT])
    questions = _questions_before(recent)

    counter: Counter = Counter()
    example: dict[str, str] = {}
    last_at: dict[str, object] = {}
    for answer in recent:
        raw = questions.get(answer.id) or ''
        key = _normalize(raw).lower()
        if not key:
            continue
        counter[key] += 1
        example.setdefault(key, _normalize(raw))
        if key not in last_at or answer.created_at > last_at[key]:
            last_at[key] = answer.created_at

    return [
        {'question': example[key], 'count': count,
         'last_at': last_at[key].isoformat() if last_at.get(key) else None}
        for key, count in counter.most_common(GAP_TOP)
    ]


def _useless_feedback(answers) -> list[dict]:
    """用户点了"没用"的回答：带上原问题、说明与回答开头 —— 这是最该被看的信号。"""
    recent = list(
        answers.filter(verdict='useless').order_by('-feedback_at', '-id')[:USELESS_LIMIT]
    )
    questions = _questions_before(recent)
    return [
        {
            'message_id': answer.id,
            'session_id': answer.session_id,
            'question': _normalize(questions.get(answer.id) or ''),
            'note': answer.feedback_note,
            'answer_preview': (answer.content or '').strip().replace('\n', ' ')[:120],
            'degraded': bool(answer.degraded),
            'degrade_reason': answer.degrade_reason,
            'lang': answer.lang,
            # 第 313 批：带上**这条回答锚定的词条**，管理端可一键跳到百科编辑页改它。
            # 没有 pest 的会话（用户直接问通用问题）这里就是空，前端据此不显示跳转。
            'pest_id': (answer.session.pest_id if answer.session else None),
            'pest_name': (
                (answer.session.pest.name_en or answer.session.pest.name)
                if answer.session and answer.session.pest else ''
            ),
            'feedback_at': (answer.feedback_at or answer.created_at).isoformat(),
        }
        for answer in recent
    ]


def _top_sources(answers) -> list[dict]:
    """被引用最多的词条（回答里 `citations[].pest_id`）。

    它回答的是"哪几条语料在撑回答"——如果某条词条被引用占比异常高，
    说明语料分布不均；如果某条被引用了却总被评没用，说明是语料写得不清楚。

    ⚠️ 词条名要**中英都回**（第 229 批补）：这里原来只查 `name`，于是英文界面下
    「Most cited entries」后面挂着一串中文病名 —— 数据本身有 `name_en`，是接口没给。
    这个项目的约定是"数据级双语由前端按当前语言选"（同 `result_en` / `crop_type_en`），
    所以返回两个字段，不在后端猜语言。
    """
    counter: Counter = Counter()
    for citations in answers.order_by('-id').values_list('citations', flat=True)[:CITATION_SCAN_LIMIT]:
        for item in citations or []:
            pest_id = item.get('pest_id') if isinstance(item, dict) else None
            if pest_id:
                counter[int(pest_id)] += 1
    if not counter:
        return []
    rows = {
        pk: (name, name_en)
        for pk, name, name_en in PestInfo.objects.filter(
            pk__in=counter.keys(),
        ).values_list('pk', 'name', 'name_en')
    }
    return [
        {
            'pest_id': pest_id,
            # 中文名兜底：`name_en` 允许为空（老词条没填）
            'name': rows.get(pest_id, (f'#{pest_id}', ''))[0],
            'name_en': rows.get(pest_id, ('', ''))[1],
            'count': count,
        }
        for pest_id, count in counter.most_common(GAP_TOP)
    ]


class AdminAssistantStatsView(APIView):
    """`GET /api/admin/assistant/stats/` —— 助手质量看板（仅全权管理员，只读）"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 204: None},
    )
    def get(self, request):
        """聚合看板数据：总量、按语言分布、按日趋势、知识库缺口、引用榜。

        统计窗口起点取"最早展示那天的本地 00:00"而不是 `now - days`：
        否则跨零点时最早那天只算半天，趋势首尾两天会莫名凹下去。
        所有分母都用**有内容的回答数**，流式空行不参与，否则降级率被稀释。
        """
        if not is_full_admin(request.user):
            return Response(
                {'detail': '仅全权管理员可查看助手质量看板'},
                status=status.HTTP_403_FORBIDDEN,
            )

        days = _days_from(request)
        now = timezone.now()
        # 第 233 批：窗口按**本地日**对齐（与趋势桶同一把尺子）：
        #   · 统计窗口从"最早展示那天的 00:00 本地时间"开始 —— 原来的 now-days
        #     会在跨零点时让最早那天少算半天；
        #   · trend 的末端日期用 localdate()，不要用 now.date()（那是 UTC 日期）。
        today = timezone.localdate()
        start_day = today - timedelta(days=days - 1)
        since = datetime.combine(start_day, time.min)
        if settings.USE_TZ:
            since = timezone.make_aware(since)

        questions = AssistantMessage.objects.filter(role='user', created_at__gte=since)
        # 流式回答会先建空行再回填；统计里只算**有内容**的回答，
        # 否则一条失败的空行会把降级率的分母抬高。
        answers = (
            AssistantMessage.objects
            .filter(role='assistant', created_at__gte=since)
            .exclude(content='')
        )

        question_count = questions.count()
        answer_count = answers.count()
        degraded = answers.filter(degraded=True).count()
        helpful = answers.filter(verdict='helpful').count()
        useless = answers.filter(verdict='useless').count()

        latency = answers.filter(degraded=False).aggregate(avg=Avg('latency_ms'))['avg'] or 0

        payload = {
            'range': {'days': days, 'start': since.isoformat(), 'end': now.isoformat()},
            'totals': {
                'questions': question_count,
                'answers': answer_count,
                'degraded': degraded,
                'degraded_rate': round(degraded / answer_count, 4) if answer_count else 0.0,
                'no_source': answers.filter(degrade_reason='no_source').count(),
                'rate_limited': answers.filter(degrade_reason='rate_limited').count(),
                'session_full': answers.filter(degrade_reason='session_full').count(),
                'llm_error': answers.filter(degrade_reason__startswith='llm_error').count(),
                'llm_disabled': answers.filter(degrade_reason='llm_disabled').count(),
                'helpful': helpful,
                'useless': useless,
                'useless_rate': round(useless / (helpful + useless), 4) if (helpful + useless) else 0.0,
                'avg_latency_ms': int(latency),
                'tokens': _token_totals(answers),
                # 第 594 批：质量结构指标（引用支撑 / 剂量缺失 / 低分检索）
                **_quality_metrics(answers),
            },
            'languages': {
                row['lang'] or 'zh': row['n']
                for row in answers.values('lang').annotate(n=Count('id'))
            },
            'trend': _trend(questions, answers, days, today),
            'gaps': {
                'no_source_questions': _gap_questions(answers.filter(degrade_reason='no_source')),
                'useless': _useless_feedback(answers),
                # 第 364 批：把"答不上来的问题"聚成"该补什么"的结论，
                # 否则管理员看完原始问题列表仍然不知道该动手做什么。
                'suggested_entries': _suggested_entries(
                    _gap_questions(answers.filter(degrade_reason='no_source'))),
            },
            'top_sources': _top_sources(answers),
        }
        return Response(payload)


# ══════════════════════════════════════════════════════════════════════
# 第 458 批：问答明细（列表 + 详情）
# ----------------------------------------------------------------------
# 起因：外部实测说"对话记录、工具调用明细没看到"。其实 `OpsAssistantTurn`
# 一直在存（question/answer/intent/tool_calls/degraded/degrade_reason/latency/
# usage/model），只是管理端只给聚合数字，没有单轮下钻。
#
# ⚠️ `tool_calls` 里**只有 name/ok/ms/error**，没有返回值 —— 这是刻意的
#    （见 `models_assistant_ops` 的注释：返回值含部署细节，落库会扩大泄露面）。
#    所以详情页能回答"调了什么、成不成、多久"，不能回答"返回了什么"。
# ══════════════════════════════════════════════════════════════════════

ANSWER_SNIPPET = 160


def _turn_payload(row, *, detail: bool = False) -> dict:
    """一条问答的展示载荷。列表只要摘要，详情给全量 `tool_calls`。"""
    tools = row.tool_calls or []
    data = {
        'id': row.id,
        'question': row.question,
        'answer_snippet': (row.answer or '')[:ANSWER_SNIPPET],
        'intent': row.intent,
        'degraded': row.degraded,
        'degrade_reason': row.degrade_reason,
        'verified': row.verified,
        'latency_ms': row.latency_ms,
        'model': row.model,
        'created_at': row.created_at,
        'tool_count': len(tools),
        'tool_names': [item.get('name') for item in tools if isinstance(item, dict)],
        'failed_tools': [
            item.get('name') for item in tools
            if isinstance(item, dict) and not item.get('ok')
        ],
        'user': getattr(row.user, 'username', '') if row.user_id else '',
        'verdict': row.verdict,
        'feedback_note': row.feedback_note,
    }
    if detail:
        data['answer'] = row.answer
        data['tool_calls'] = tools
        data['usage'] = row.usage or {}
    return data


class AdminAssistantTurnListView(APIView):
    """`GET /api/admin/assistant/turns/?days=7&degraded=1&page=1&page_size=20`"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '仅全权管理员可查看助手问答明细'},
                            status=status.HTTP_403_FORBIDDEN)

        days = _days_from(request)
        queryset = OpsAssistantTurn.objects.select_related('user').filter(
            created_at__gte=timezone.now() - timedelta(days=days),
        )

        degraded_param = (request.query_params.get('degraded') or '').strip().lower()
        if degraded_param in ('1', 'true', 'yes'):
            queryset = queryset.filter(degraded=True)
        elif degraded_param in ('0', 'false', 'no'):
            queryset = queryset.filter(degraded=False)

        #: 失败工具筛选：`?failed=1` 只看"有工具报错"的轮次 —— 排查时最常用
        if (request.query_params.get('failed') or '').strip().lower() in ('1', 'true', 'yes'):
            queryset = [row for row in queryset[:500]
                        if any(not item.get('ok') for item in (row.tool_calls or [])
                               if isinstance(item, dict))]

        try:
            page = max(1, int(request.query_params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get('page_size') or 20)))
        except (TypeError, ValueError):
            page_size = 20

        total = len(queryset) if isinstance(queryset, list) else queryset.count()
        rows = (queryset[(page - 1) * page_size: page * page_size]
                if isinstance(queryset, list)
                else queryset[(page - 1) * page_size: page * page_size])
        return Response({
            'count': total,
            'page': page,
            'page_size': page_size,
            'results': [_turn_payload(row) for row in rows],
        })


class AdminAssistantTurnDetailView(APIView):
    """`GET /api/admin/assistant/turns/<id>/` —— 单轮明细（含 tool_calls 全量）"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, turn_id: int):
        if not is_full_admin(request.user):
            return Response({'detail': '仅全权管理员可查看助手问答明细'},
                            status=status.HTTP_403_FORBIDDEN)
        row = OpsAssistantTurn.objects.select_related('user').filter(pk=turn_id).first()
        if row is None:
            return Response({'detail': '这条问答不存在（可能已被清理）'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(_turn_payload(row, detail=True))


class AdminAssistantTurnFeedbackView(APIView):
    """`POST /api/admin/assistant/turns/<id>/feedback/` —— 给一轮问答打"有用 / 没用"。

    第 460 批。为什么加：农户侧助手早有 verdict，运维助手没有 ——
    于是"哪类问题答得不好"在运维侧只能靠降级率猜。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, turn_id: int):
        if not is_full_admin(request.user):
            return Response({'detail': '仅全权管理员可评价助手回答'},
                            status=status.HTTP_403_FORBIDDEN)

        row = OpsAssistantTurn.objects.filter(pk=turn_id).first()
        if row is None:
            return Response({'detail': '这条问答不存在（可能已被清理）'},
                            status=status.HTTP_404_NOT_FOUND)

        verdict = str(request.data.get('verdict') or '').strip().lower()
        if verdict not in ('helpful', 'useless'):
            return Response({'detail': 'verdict 只能是 helpful 或 useless'},
                            status=status.HTTP_400_BAD_REQUEST)

        note = str(request.data.get('note') or '').strip()[:200]
        row.verdict = verdict
        row.feedback_note = note
        row.feedback_at = timezone.now()
        row.save(update_fields=['verdict', 'feedback_note', 'feedback_at'])
        return Response({'id': row.id, 'verdict': row.verdict,
                         'feedback_note': row.feedback_note,
                         'feedback_at': row.feedback_at})
