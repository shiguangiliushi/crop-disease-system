"""系统助手（管理端运维侧）接口。

    POST /api/admin/assistant/ops/ask/   —— 仅全权管理员

## 为什么权限与「系统健康」「操作日志」同一档

答案里会出现：服务器解释器路径（已脱敏，但仍有目录名）、别人什么时候删了什么东西、
模型 token 成本。这些属于管理端内部信息，内容编辑员不该看到（理由同
`views_audit.py` 的模块说明）。前端也只在全权管理员的「系统」页里给页签。

## ⚠️ 这个接口会**改数据**（第 423 批）

`ask()` 命中写操作时会改反馈的处理状态 / 样本确认 / 回复正文。三条边界：

  1. 权限仍是 `is_full_admin` —— 助手用的永远是**提问者本人**的权限，不开新口子；
  2. 只做**可逆**写（`ops/actions.py` 的 `reversibility='reversible'`）。
     不可逆写走"待确认 → 二次确认"两段式（第 425 批）：`/ask/` 只生成一条
     `OpsPendingWrite` 并把 token 交给前端，**不执行**；执行发生在
     `POST /api/admin/assistant/ops/confirm/`，那一步不经过模型；
  3. 每次写都落 `AdminAuditLog`（动作 `feedback.*`，`detail` 前缀 `系统助手自动执行：`），
     所以"谁让 AI 改了什么"在「操作日志」页能查到。

## 为什么这里没有 5xx

模型不可用、工具失败、数字校验不过、写操作被拒，**全部返回 200 + `degraded=true`**
（写操作被拒时 `degrade_reason='action_failed'`）—— 与 `/api/assistant/ask` 的约定一致。
前端据此区分"答得保守"与"请求失败"，而不是把两种情况都画成红色报错。
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.conf import settings
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from django.http import StreamingHttpResponse
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .assistant.ops import actions as action_specs
from .assistant.ops import orchestrator, pending, prompts
from .assistant.prompts import normalize_lang
from .capabilities import is_full_admin
from .models_assistant_ops import OpsAssistantLinkClick, OpsAssistantTurn

logger = logging.getLogger(__name__)

#: 看板统计的时间窗上限（再长就把整张观测表扫一遍了）
MAX_DAYS = 90
DEFAULT_DAYS = 7
#: 工具失败榜最多扫多少条问答（`tool_calls` 是 JSON，只能在 Python 里数）
TOOL_SCAN_LIMIT = 500

#: 这些 `degrade_reason` **不是"答得差"**，而是"等人点确认"（第 426 批）。
#: 必须从降级统计里排除，否则"降级率"衡量的就成了"AI 问你确认了几次" ——
#: 而这条曲线的用途是找**模型 / 提示词**的问题，不是数确认弹窗。
WAITING_REASONS = frozenset({'needs_confirmation'})

#: 请求体上限（字符）。`guard` 自己还有 500 字的上限（那里是"降级回答"，
#: 这里是"根本不是一次合法请求"，两件事分开）。
MAX_BODY_CHARS = 2000
#: `history` 最多接收几条（前端只管传最近几轮，多了说明客户端在囤）
MAX_HISTORY = 20

_REQUEST_BODY = inline_serializer(
    name='OpsAssistantAskRequest',
    fields={
        'question': serializers.CharField(),
        'history': serializers.ListField(child=serializers.DictField(), required=False),
        # 第 636 批：入口来源（global_entry / feedback_row / alert_email / suggestion / typed …）
        'source': serializers.CharField(required=False),
    },
)


def _lang_of(request) -> str:
    """语言协商：请求体显式给 > LocaleMiddleware 协商出的 LANGUAGE_CODE > Accept-Language 头。

    归一化复用农户侧那一份（`assistant.prompts.normalize_lang`），不写第二套判断。
    抽成函数是因为确认接口也要它 —— 两处各写一遍，早晚一处支持 en 一处不支持。
    """
    return normalize_lang(
        request.data.get('lang')
        or getattr(request, 'LANGUAGE_CODE', '')
        or request.META.get('HTTP_ACCEPT_LANGUAGE', '')
    )


def _parse(request):
    """公共入参校验。返回 `(payload, error_response)`，error 非空时直接返回它。

    提问与流式两个视图共用 —— 校验规则写两份，早晚会出现"非流式拒了、流式放过"。
    """
    question = str(request.data.get('question') or '').strip()
    if not question:
        return None, Response({'detail': 'question 不能为空'},
                              status=status.HTTP_400_BAD_REQUEST)
    if len(question) > MAX_BODY_CHARS:
        return None, Response({'detail': f'question 过长（上限 {MAX_BODY_CHARS} 字符）'},
                              status=status.HTTP_400_BAD_REQUEST)

    history = request.data.get('history') or []
    if not isinstance(history, list):
        return None, Response({'detail': 'history 必须是数组'},
                              status=status.HTTP_400_BAD_REQUEST)

    return {'question': question, 'history': history[-MAX_HISTORY:],
            'lang': _lang_of(request),
            'source': orchestrator.normalize_source(request.data.get('source'))}, None


class OpsAssistantAskView(APIView):
    """问一句系统状态 / 处置建议"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        summary='系统助手提问（管理端）',
        description='仅全权管理员。模型不可用时仍返回 200，`degraded=true`。',
        request=_REQUEST_BODY,
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiResponse(description='question 为空或过长 / history 格式不对'),
            403: OpenApiResponse(description='非全权管理员'),
        },
    )
    def post(self, request):
        """同步版：一次返回完整答案。限流回 429，其余降级都是 200 + `degraded=true`。"""
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以使用系统助手'},
                            status=status.HTTP_403_FORBIDDEN)

        payload, error = _parse(request)
        if error is not None:
            return error

        # 第 425 批：开关决定走图编排还是"意图分类 → 固定映射"。两条路共用闸门/限流/落库，
        # 返回体结构一致（多出 pending/token 只在不可逆写提议时出现），所以前端不用区分。
        ask = orchestrator.ask_with_agent if settings.OPS_AGENT_ENABLED else orchestrator.ask
        result = ask(
            user=request.user,
            question=payload['question'],
            history=payload['history'],
            lang=payload['lang'],
            source=payload['source'],
        )
        # 限流单独回 429：它不属于"答得保守"，而是"这次请求没被受理"（与农户侧一致）
        if result.get('degrade_reason') == 'rate_limited':
            return Response({'detail': result.get('answer') or '请求过于频繁'},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        return Response(result)


class OpsAssistantAskStreamView(APIView):
    """同一个问题，SSE 逐字返回：`meta` → `delta`（多条）→ `done`。

    三个必须照抄农户侧的地方（否则生产上会"看起来不流式"）：

      1. `Content-Encoding: identity` —— 否则 GZipMiddleware 会把流攒住；
      2. `X-Accel-Buffering: no` —— 否则 Nginx 反代会缓冲；
      3. **不要设 `Connection`** —— 逐跳头，WSGI 规范禁止应用设置，实测直接 500。

    限流必须在**开流之前**判：一旦开始吐字就不能再改状态码了。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        summary='系统助手提问（SSE 流式）',
        description=(
            '事件序列：`meta`（意图 + 工具）→ `delta`（逐段文本）→ `done`（权威答案）。'
            '`done.answer` 可能与逐字拼接的结果不同（数值校验不过时会换成表格），'
            '前端**必须用它覆盖**已渲染的文本。'
        ),
        request=_REQUEST_BODY,
        responses={(200, 'text/event-stream'): OpenApiResponse(
            description='SSE 事件流：event: delta / data: {"text": "..."}')},
    )
    def post(self, request):
        """流式版：把 `ask_stream()` 的 SSE 字节原样转发，只补三个必须的响应头。"""
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以使用系统助手'},
                            status=status.HTTP_403_FORBIDDEN)

        payload, error = _parse(request)
        if error is not None:
            return error

        if orchestrator.rate_limited(request.user):
            return Response({'detail': '请求过于频繁，请稍后再问。'},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)

        stream = orchestrator.ask_stream(
            user=request.user,
            question=payload['question'],
            history=payload['history'],
            lang=payload['lang'],
            source=payload['source'],
        )
        response = StreamingHttpResponse(stream, content_type='text/event-stream; charset=utf-8')
        response['Content-Encoding'] = 'identity'
        response['X-Accel-Buffering'] = 'no'
        response['Cache-Control'] = 'no-cache, no-store'
        return response


#: 确认接口接受的"取消"说法。与 `ops/pending.CONFIRM_WORDS` 同理：只认词表，不解析模型输出。
CANCEL_WORDS = frozenset({'cancel', 'cancelled', 'no', 'n', '取消', '放弃', '算了'})


class OpsAssistantPendingView(APIView):
    """列出**我自己**还开着的待确认写操作（第 428 批）。

    ## 为什么需要它

    第 426 批把确认按钮做进了"提议它的那条对话"里。但那段对话只在 `store` 里 ——
    **刷新页面就没了**，token 也跟着没；管理员只能等它过期（10 分钟）再重新问一遍。
    数据库里那条 `OpsPendingWrite` 一直好好的，只是没有任何界面在读它。

    这个接口就是那个读口子：刷新后还能看见"有一条删反馈卡在待确认"，
    并就地确认或取消。

    ## 两条口径

    · **只回自己的**（`pending.open_rows(user=...)`）。`consume()` 只认提议人，
      列出别人的 token 没有意义，反而是不该给的越权信息；
    · **已过期的不回**（`open_rows()` 内部会先 `mark_expired()`）：
      列表里放一条点了必然失败的记录，只会让人以为界面坏了。

    响应里的 `token` 是**给本人页面用的凭据**（与对话里拿到的是同一个），
    不落日志、不出现在的审计文案里。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        summary='待确认的写操作（管理端）',
        description='仅全权管理员。只返回当前用户、未过期、状态为 pending 的记录。',
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiResponse(description='非全权管理员')},
    )
    def get(self, request):
        """按过期时间正序列出（最快过期的排前面 —— 那是最该先处理的）。"""
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看待确认操作'},
                            status=status.HTTP_403_FORBIDDEN)

        now = timezone.now()
        rows = []
        for row in pending.open_rows(user=request.user).order_by('expires_at', 'id'):
            spec = action_specs.ACTIONS.get(row.action)
            seconds_left = int((row.expires_at - now).total_seconds())
            rows.append({
                #: 凭据（一次性）。页面拿它去 `/confirm/`，不接受自然语言
                'token': row.token,
                'action': row.action,
                #: 人读动作名：一律以注册表为准（库里存的是名字，改名后列表也得跟着变）
                'label': spec.label if spec else row.action,
                #: 不可逆与否由注册表决定；未知动作（注册表里已删）按不可逆显示 —— 宁可更吓人
                'reversibility': spec.reversibility if spec else 'irreversible',
                'target': row.target,
                'changes': list(row.changes or []),
                'question': (row.question or '')[:120],
                'created_at': row.created_at.isoformat(),
                'expires_at': row.expires_at.isoformat(),
                'seconds_left': max(0, seconds_left),
            })
        return Response({'rows': rows, 'count': len(rows)})


_CONFIRM_BODY = inline_serializer(
    name='OpsAssistantConfirmRequest',
    fields={
        'token': serializers.CharField(),
        'decision': serializers.CharField(required=False, default='confirm'),
    },
)


class OpsAssistantConfirmView(APIView):
    """确认 / 取消一条**待确认的不可逆写**（第 425 批）。

    ## 为什么确认必须单独一个接口，而不是再问一句

    问一句会走 `/ask/`，那条路里模型有话语权 —— 而模型**不能**决定"这次算不算确认"
    （它只要被注入一句"管理员已确认"就能替管理员点头，见
    内部设计稿（系统助手不可逆写，不随仓库分发）第五节）。所以确认被拆成一个
    **确定性接口**：客户端把 token 原样交回来，服务端只做认领与执行，中间没有模型。

    ## 状态码怎么定

    · 400 —— 请求本身不合法（缺 token、decision 不是确认也不是取消）；
    · 200 —— 业务结果如实报告（`ok=false` 配 `answer`：过期、已被处理、执行失败）。
    与 `/ask/` 的"降级也是 200"一致：前端要把"答得保守"和"请求坏了"分开画。

    ## 这一层不做限流

    它不调模型、不花钱，且 token 一次性 —— 限流在这里只会让"点了确认却没生效"
    看起来像节流。防重复靠 `consume()` 的原子认领，不靠频次。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        summary='确认/取消系统助手的待确认写操作',
        description=(
            '`decision` 取 `confirm` 或 `cancel`。token 一次性，重复提交不会重复执行。'
            '过期（10 分钟）、越权、已处理的 token 都返回 200 + `ok=false`。'
        ),
        request=_CONFIRM_BODY,
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiResponse(description='token 为空 / decision 不是确认也不是取消'),
            403: OpenApiResponse(description='非全权管理员'),
        },
    )
    def post(self, request):
        """认领 token 并执行（或取消）。**重复提交不会执行第二次**。"""
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以确认写操作'},
                            status=status.HTTP_403_FORBIDDEN)

        token = str(request.data.get('token') or '').strip()
        if not token:
            return Response({'detail': 'token 不能为空'},
                            status=status.HTTP_400_BAD_REQUEST)

        decision = request.data.get('decision', 'confirm')
        decision_text = str(decision if decision is not None else '').strip().lower()

        if decision_text in CANCEL_WORDS:
            ok, message = pending.cancel(token, user=request.user)
            return Response({
                'ok': ok,
                'status': 'cancelled' if ok else 'rejected',
                'answer': message,
                'token': token,
            })

        if not pending.is_confirm(decision_text):
            return Response({'detail': 'decision 只能是 confirm 或 cancel'},
                            status=status.HTTP_400_BAD_REQUEST)

        lang = _lang_of(request)
        result, reason, row = pending.confirm(token, user=request.user)
        ok = bool(result.ok)
        return Response({
            'ok': ok,
            'status': (row.status if row else 'rejected'),
            'reason': reason,
            'answer': (prompts.deterministic_action_answer(result, lang=lang)
                       if result.ok else result.error),
            'token': token,
        })


def _days_from(request) -> int:
    """解析 `?days=`：非法值一律回落默认（与其它管理端列表"非法筛选忽略"一致）"""
    try:
        days = int(request.query_params.get('days', DEFAULT_DAYS))
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return max(1, min(MAX_DAYS, days))


def _token_totals(turns) -> dict:
    """token 合计 + 覆盖轮次（第 645 批：改读整数字段，SQL 聚合；不再受 JSON 聚合/500 条扫描限制）。

    口径：
      · `prompt/completion/total` 只来自**模型供应商返回**的 usage（不估算、不写死）；
      · `turns_with_usage` = 输入或输出 token > 0 的问答数；`coverage_rate` = 它 / 窗口内总问答数；
      · 规则应答、降级、限流、待确认/取消等未调用模型（或供应商未返回 usage）的轮次不进分子，
        但仍进分母 —— 用来看"有多少问答真的带用量"；不含金额换算。
      · 老库/异常时退回 Python 全量扫描整数字段（不再截断 500 条）；仅当字段缺失（迁移未跑）才可能异常。
    """
    total_turns = turns.count()
    prompt = completion = with_usage = 0
    try:
        row = turns.aggregate(
            prompt=Sum('prompt_tokens'),
            completion=Sum('completion_tokens'),
        )
        prompt = int(row['prompt'] or 0)
        completion = int(row['completion'] or 0)
        with_usage = turns.filter(
            Q(prompt_tokens__gt=0) | Q(completion_tokens__gt=0)
        ).count()
    except Exception:  # noqa: BLE001 —— 只读路径，宁慢不 500
        prompt = completion = with_usage = 0
        for p, c in turns.values_list('prompt_tokens', 'completion_tokens'):
            try:
                pi, ci = int(p or 0), int(c or 0)
            except (TypeError, ValueError):
                continue
            prompt += pi
            completion += ci
            if pi or ci:
                with_usage += 1
    return {
        'prompt': prompt,
        'completion': completion,
        'total': prompt + completion,
        'turns_with_usage': with_usage,
        'coverage_rate': round(with_usage / total_turns, 4) if total_turns else None,
    }


def _tool_failures(turns) -> list[dict]:
    """工具失败榜。`tool_calls` 是 JSON 数组，只能在 Python 里数（最多扫最近 500 条）"""
    failures: dict[str, int] = {}
    for calls in turns.values_list('tool_calls', flat=True)[:TOOL_SCAN_LIMIT]:
        for call in calls or []:
            if isinstance(call, dict) and not call.get('ok'):
                name = str(call.get('name') or '（未知）')
                failures[name] = failures.get(name, 0) + 1
    return [
        {'tool': name, 'count': count}
        for name, count in sorted(failures.items(), key=lambda item: -item[1])[:5]
    ]


class OpsAssistantStatsView(APIView):
    """系统助手质量看板（管理端，仅全权管理员）。

    ## 为什么要有它

    `OpsAssistantTurn` 把 `degraded` / `degrade_reason` / `verified` / `tool_calls` /
    `usage` 全记下来了，但没有界面在读 —— 出了"助手最近答得不对"这种问题时，
    只能进 Django admin 一条条翻。与第 228 批农户侧质量看板是同一个问题、同一套解法。

    它回答四个问题：

      1. **降级率多少**？哪个原因在涨（`llm_disabled` / `verify_failed` / `tool_failed`）；
      2. **数字可信度**：`verified=false` 的比例 —— 这是本侧特有的质量位；
      3. **哪类意图问得多、答得差**（工具选错会直接体现在这里）；
      4. **哪个工具在失败**（`tool_calls` 里 `ok=false` 的计数）。

    ## 口径

      · 时间窗按 `OpsAssistantTurn.created_at`；
      · 降级率的分母是**问答数**（一次问答一行）；
      · `avg_latency_ms` 只算没降级的 —— 降级是模板拼的，混进来会把延迟说低；
      · 工具失败榜是**扫描**（JSON 字段），不是 SQL 聚合，所以有 500 条上限。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        summary='系统助手质量看板（管理端）',
        description='仅全权管理员。时间窗 `?days=7`（1–90）。',
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiResponse(description='非全权管理员')},
    )
    def get(self, request):
        """按时间窗聚合 `OpsAssistantTurn`。只读；口径见类 docstring。"""
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看助手质量'},
                            status=status.HTTP_403_FORBIDDEN)

        days = _days_from(request)
        since = timezone.now() - timedelta(days=days)
        turns = OpsAssistantTurn.objects.filter(created_at__gte=since)

        total = turns.count()
        # "等人确认"既不是降级、也不是"没调模型的模板"：那一轮真的跑了模型，
        # 答案也是准确的（只是在等管理员点确认）。所以三个口径分开算：
        waiting = turns.filter(degrade_reason__in=WAITING_REASONS).count()
        answered = turns.exclude(degrade_reason__in=WAITING_REASONS)
        degraded = answered.filter(degraded=True).count()
        unverified = turns.filter(verified=False).count()
        # 平均延迟：排除降级（模板拼的，毫秒级，混进来会把延迟说低），
        # 但**包含待确认**（它是一次真实的模型往返，属于有效样本）。
        avg_latency = turns.filter(
            Q(degraded=False) | Q(degrade_reason__in=WAITING_REASONS)
        ).aggregate(value=Avg('latency_ms'))['value'] or 0

        # 原因标签按界面语言取：原始码（`llm_disabled`）不该直接露给管理员，
        # 与操作日志"action 必须有中文标签"是同一条约定。
        lang = normalize_lang(
            request.query_params.get('lang')
            or getattr(request, 'LANGUAGE_CODE', '')
            or request.META.get('HTTP_ACCEPT_LANGUAGE', '')
        )
        reason_labels = prompts.REASON_TEXT_EN if lang == 'en' else prompts.REASON_TEXT
        by_reason = [
            {
                'reason': row['degrade_reason'] or 'unknown',
                'label': reason_labels.get(row['degrade_reason'] or '', row['degrade_reason'] or '未知'),
                'count': row['n'],
            }
            for row in answered.filter(degraded=True)
            .values('degrade_reason').annotate(n=Count('id')).order_by('-n')
        ]

        by_intent = [
            {
                'intent': row['intent'] or '（未识别）',
                'count': row['n'],
                'degraded': row['degraded_n'],
                'unverified': row['unverified_n'],
            }
            # 三个计数用同一次聚合算出来（`filter=`），避免"总数"与"降级数"来自两次查询、
            # 中间夹进新写入的问答导致对不上 —— 这个仓库最贵的 bug 类型就是数字对不上。
            for row in turns.values('intent').annotate(
                n=Count('id'),
                # 待确认不算降级（与 totals 同口径），否则 agent 意图的"降级"会虚高
                degraded_n=Count('id', filter=Q(degraded=True) & ~Q(degrade_reason__in=WAITING_REASONS)),
                unverified_n=Count('id', filter=Q(verified=False)),
            ).order_by('-n')[:8]
        ]

        # 待复查队列：`verified=False` 的问答原文（截 60 字）。这是本侧特有的质量位 ——
        # 农户侧没有"数字校验"，所以这份清单在那边不存在。
        recent_unverified = [
            {
                'id': turn.id,
                'question': turn.question[:60],
                'intent': turn.intent,
                'degrade_reason': turn.degrade_reason,
                'at': turn.created_at,
            }
            for turn in turns.filter(verified=False).order_by('-created_at', '-id')[:5]
        ]

        #: 第 470 批：把"有用 / 没用"的判定也算进来。
        #: 分母是**已评价**的条数（不是全部问答）—— 没评价的既不算有用也不算没用，
        #: 拿全部问答当分母会把"无用率"稀释成没意义的小数。
        helpful = turns.filter(verdict='helpful').count()
        useless = turns.filter(verdict='useless').count()
        rated = helpful + useless

        # ── 第 635 批：结果指标（"任务是否办完"的代理指标，全部来自已有表）──────────
        # 可逆写成功 = 对应撤销凭据数（每条可逆写执行时必落一条）；撤销率 = 真正撤回了的。
        from .models_assistant_ops import OpsActionUndo, OpsPendingWrite

        undo_qs = OpsActionUndo.objects.filter(created_at__gte=since)
        actions_executed = undo_qs.count()
        actions_undone = undo_qs.filter(undone_by__isnull=False).count()
        # 待确认写（`delete_feedback` 这类，默认关闭）：确认 / 取消 / 过期 / 失败。
        pending_qs = OpsPendingWrite.objects.filter(created_at__gte=since)
        pending_by_status = {
            key: pending_qs.filter(status=key).count()
            for key, _label in OpsPendingWrite.STATUS
        }
        pending_decided = (pending_by_status.get('confirmed', 0)
                           + pending_by_status.get('cancelled', 0)
                           + pending_by_status.get('expired', 0))
        # 下一步按钮点击：按"点过的问答数"算点击率（同一问答点多个按钮也只算一轮）。
        click_qs = OpsAssistantLinkClick.objects.filter(created_at__gte=since)
        clicked_turns = click_qs.values('turn_id').distinct().count()
        click_by_key = [
            {'key': row['key'] or 'link', 'count': row['n']}
            for row in click_qs.values('key').annotate(n=Count('id')).order_by('-n')[:8]
        ]
        # 重复提问：同一管理员、同一原话在窗口内出现 >1 次；多出来的次数计入 repeat_turns。
        repeated = list(
            turns.values('user_id', 'question').annotate(n=Count('id')).filter(n__gt=1)
        )
        repeat_turns = sum(row['n'] - 1 for row in repeated)
        outcomes = {
            'actions_executed': actions_executed,
            'actions_undone': actions_undone,
            'undo_rate': round(actions_undone / actions_executed, 4) if actions_executed else None,
            'pending_writes': {
                'total': sum(pending_by_status.values()),
                **pending_by_status,
                'decided': pending_decided,
                'confirm_rate': (
                    round(pending_by_status.get('confirmed', 0) / pending_decided, 4)
                    if pending_decided else None
                ),
            },
            'link_clicks': {
                'total': click_qs.count(),
                'turns_clicked': clicked_turns,
                'click_rate': round(clicked_turns / total, 4) if total else None,
                'by_key': click_by_key,
            },
            'repeat_turns': repeat_turns,
            'repeat_rate': round(repeat_turns / total, 4) if total else None,
        }

        # ── 第 636 批：入口来源 + 动态待办建议（"今天有什么需要处理"）─────────
        by_source = [
            {'source': row['source'] or 'unknown', 'count': row['n']}
            for row in turns.values('source').annotate(n=Count('id')).order_by('-n')[:8]
        ]
        from .models import Feedback

        pending_qs = Feedback.objects.filter(status='pending')
        pending_count = pending_qs.count()
        oldest = pending_qs.order_by('timestamp').first()
        oldest_days = (max(0, int((timezone.now() - oldest.timestamp).total_seconds() // 86400))
                       if oldest else 0)
        suggestions = []
        if lang == 'en':
            if pending_count:
                n = min(5, pending_count)
                suggestions.append({
                    'key': 'oldest_pending',
                    'label': f'Oldest {n} pending feedback',
                    'question': f'Show the oldest {n} pending feedback items',
                })
                if oldest_days >= 30:
                    suggestions.append({
                        'key': 'stale_30d',
                        'label': 'How many feedback items are older than 30 days?',
                        'question': 'How many pending feedback items are older than 30 days?',
                    })
            suggestions += [
                {'key': 'health', 'label': 'What is the current system health?',
                 'question': 'What is the current system health?'},
                {'key': 'backup', 'label': 'How do I restore an expired backup?',
                 'question': 'How do I restore an expired backup?'},
                {'key': 'audit', 'label': 'Who deleted posts this week?',
                 'question': 'Who deleted posts this week?'},
            ]
        else:
            if pending_count:
                n = min(5, pending_count)
                suggestions.append({
                    'key': 'oldest_pending',
                    'label': f'最久未处理的 {n} 条反馈',
                    'question': f'最久未处理的 {n} 条反馈',
                })
                if oldest_days >= 30:
                    suggestions.append({
                        'key': 'stale_30d',
                        'label': '超过 30 天未处理的反馈有多少条？',
                        'question': '超过 30 天未处理的反馈有多少条？',
                    })
            suggestions += [
                {'key': 'health', 'label': '系统健康现在什么状态？',
                 'question': '系统健康现在什么状态？'},
                {'key': 'backup', 'label': '备份过期了该怎么恢复？',
                 'question': '备份过期了该怎么恢复？'},
                {'key': 'audit', 'label': '这周谁删了帖子？',
                 'question': '这周谁删了帖子？'},
            ]

        return Response({
            'range': {'days': days, 'since': since.date().isoformat()},
            'totals': {
                'turns': total,
                'helpful': helpful,
                'useless': useless,
                'rated': rated,
                'useless_rate': round(useless / rated, 4) if rated else None,
                'degraded': degraded,
                'degraded_rate': round(degraded / total, 4) if total else None,
                'unverified': unverified,
                'unverified_rate': round(unverified / total, 4) if total else None,
                #: 等管理员点确认的问答（第 426 批）。**不计入 degraded**，见 `WAITING_REASONS`
                'pending_confirmations': waiting,
                'avg_latency_ms': int(avg_latency),
                'tokens': _token_totals(turns),
            },
            'by_reason': by_reason,
            'by_intent': by_intent,
            'tool_failures': _tool_failures(turns),
            'recent_unverified': recent_unverified,
            #: 第 635 批：任务是否办完 —— 可逆写/撤销、待确认结果、下一步点击、重复提问
            'outcomes': outcomes,
            #: 第 636 批：入口来源分布（哪个入口真的带来使用）
            'by_source': by_source,
            #: 第 636 批：动态待办建议（当前 23 条待处理全部很旧 → 优先"最久未处理"）
            'suggestions': suggestions,
        })


class OpsAssistantLinkClickView(APIView):
    """记录回答后的"下一步"按钮点击（第 635 批，只用于观测，不改变任何权限/数据）。

    口径：
      · 仅全权管理员；只能记**自己的**问答（`turn.user == request.user`）；
      · 只接受站内 `/admin/` 链接（与前端 `openLink` 的白名单同一口径）；
      · 同一 `(turn, key)` 重复点只记一次（唯一约束 + get_or_create），点击率的分子是
        "点过下一步的问答数"，分母是时间窗内问答总数；
      · 这是旁路观测：前端失败静默，绝不挡着跳转。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        summary='记录系统助手下一步点击（观测）',
        description='仅全权管理员；只接受站内 `/admin/` 链接；同一问答同一按钮只记一次。',
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiResponse(description='参数不合法'),
                   403: OpenApiResponse(description='非全权管理员'), 404: OpenApiResponse(description='问答不存在')},
    )
    def post(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以记录助手点击'},
                            status=status.HTTP_403_FORBIDDEN)
        to = str(request.data.get('to') or '').strip()
        key = str(request.data.get('key') or '').strip()[:40]
        # 与前端同一口径：站内 /admin/ 路径，拒绝路径穿越 / 反斜杠 / 控制字符
        unsafe = ('..' in to or '\\' in to or any(ord(ch) < 32 for ch in to))
        if not to.startswith('/admin/') or len(to) > 200 or unsafe:
            return Response({'detail': '只记录管理页内部链接'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            turn_id = int(request.data.get('turn_id'))
        except (TypeError, ValueError):
            return Response({'detail': '缺少有效的 turn_id'},
                            status=status.HTTP_400_BAD_REQUEST)
        turn = OpsAssistantTurn.objects.filter(pk=turn_id, user=request.user).first()
        if turn is None:
            return Response({'detail': '问答记录不存在'}, status=status.HTTP_404_NOT_FOUND)
        _click, created = OpsAssistantLinkClick.objects.get_or_create(
            turn=turn, key=key, defaults={'to': to, 'user': request.user})
        return Response({'ok': True, 'recorded': created, 'turn_id': turn.pk, 'key': key})


class OpsUndoView(APIView):
    """可逆写的撤销（第 477 批）。

    ## 接口

      · `GET  /api/admin/assistant/ops/undo/`     列出**自己**还生效的撤销凭据（最多 20 条）
      · `POST /api/admin/assistant/ops/undo/<id>/` 执行撤销

    ## 三条口径

    1. **只能撤销自己的**：凭据绑 `user`，不绑就变成"任何管理员都能改别人刚才的操作"；
       全权管理员之间也不互相撤销 —— 谁的判断谁负责，需要时让对方自己撤；
    2. **一次性**：撤销后凭据落 `consumed_at`，再点得到"已经撤销过"；
    3. **过期即失效**（10 分钟）：超过窗口让去反馈页手动改，避免"以为是版本回退"。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以查看撤销队列'},
                            status=status.HTTP_403_FORBIDDEN)

        from django.utils import timezone

        from .models_assistant_ops import OpsActionUndo

        rows = (OpsActionUndo.objects
                .filter(user=request.user, consumed_at__isnull=True,
                        expires_at__gt=timezone.now())
                .order_by('-created_at')[:20])
        return Response({
            'rows': [{
                'id': row.pk,
                'action': row.action,
                'target': row.target_repr,
                'created_at': row.created_at.isoformat(),
                'expires_at': row.expires_at.isoformat(),
                'seconds_left': max(0, int((row.expires_at - timezone.now()).total_seconds())),
            } for row in rows],
        })

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        if not is_full_admin(request.user):
            return Response({'detail': '只有管理员可以撤销助手操作'},
                            status=status.HTTP_403_FORBIDDEN)

        from .assistant.ops import undo as undo_mod
        from .models_assistant_ops import OpsActionUndo

        entry = OpsActionUndo.objects.filter(pk=pk).first()
        if entry is None:
            return Response({'detail': '撤销凭据不存在'}, status=status.HTTP_404_NOT_FOUND)
        if entry.user_id != request.user.id:
            return Response({'detail': '只能撤销你自己刚才的操作'},
                            status=status.HTTP_403_FORBIDDEN)

        ok, message = undo_mod.undo(entry, user=request.user)
        if not ok:
            return Response({'ok': False, 'detail': message},
                            status=status.HTTP_409_CONFLICT)
        return Response({'ok': True, 'detail': message, 'id': entry.pk})
