"""管理端全局搜索（第 576 批）

================================================================================
它解决什么
================================================================================
后台有 17 个页面，"找一个用户 / 一条反馈 / 一个帖子"要自己判断该去哪个页面、
再在页面里筛一遍。这一条把五类对象一次性搜出来并给出跳转链接。

================================================================================
安全：**每一类都按调用者自己的权限裁剪**
================================================================================
搜索最容易出的事故是"越权看到别人的东西"，所以这里不是"先搜再过滤展示"，
而是**没权限的类别根本不查**：

| 类别 | 需要的授权 |
|---|---|
| 用户 | `USER_ADMIN` 能力（能看到他人邮箱/手机，比内容侧敏感） |
| 反馈 | 反馈模块 |
| 帖子 | 论坛 **或** 审核模块（与内容页三个页签的判定一致） |
| 国内新闻 / 病害百科 | 对应内容模块 |

另外：
* 关键字长度下限 2 —— 单字搜索等于全表扫，且结果没有意义；
* 每组最多 5 条、总计最多 25 条 —— 命令面板是"快速跳转"，不是报表；
* 用户结果只回 `username` / 姓名 / 邮箱掩码，**不回密码、token 等任何凭证字段**。
"""

import logging

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .capabilities import (
    CAP_CONTENT,
    CAP_USER_ADMIN,
    MODULE_FEEDBACK,
    MODULE_FORUM,
    MODULE_NEWS,
    MODULE_PESTS,
    MODULE_REVIEW,
    has_capability,
    has_content_module,
)

logger = logging.getLogger(__name__)

#: 关键字最短长度：单字搜索既慢又没有意义
MIN_KEYWORD = 2
#: 每组最多返回条数
PER_GROUP = 5
#: 总量上限（前端命令面板不宜滚动过长）
MAX_TOTAL = 25


#: 角色 → 中文（`get_role_display()` 是英文，中文后台里混排会显得像 bug）
_ROLE_LABELS_ZH = {'ADMIN': '管理员', 'EDITOR': '信息编辑员', 'USER': '普通用户'}


def _mask_email(email: str) -> str:
    """邮箱脱敏：`ab***@example.com`。

    搜索结果会被"顺手截图"（培训、答疑），完整邮箱没必要每次都露出来。
    """
    if not email or '@' not in email:
        return email or ''
    name, domain = email.split('@', 1)
    if len(name) <= 2:
        return f'{name[:1]}***@{domain}'
    return f'{name[:2]}***@{domain}'


def _user_items(keyword: str) -> list[dict]:
    from .models import CustomUser

    rows = CustomUser.objects.filter(
        Q(username__icontains=keyword) | Q(email__icontains=keyword)
        | Q(first_name__icontains=keyword) | Q(last_name__icontains=keyword),
    ).order_by('-last_login')[:PER_GROUP]
    items = []
    for user in rows:
        subtitle = ' · '.join(filter(None, [
            _ROLE_LABELS_ZH.get(user.role, user.get_role_display()),
            _mask_email(user.email),
        ]))
        items.append({
            'title': user.username,
            'subtitle': subtitle,
            'url': f'/admin/users?search={user.username}',
        })
    return items


def _feedback_items(keyword: str) -> list[dict]:
    from .models import Feedback

    rows = Feedback.objects.filter(
        Q(suggestion__icontains=keyword) | Q(disease_name__icontains=keyword),
    ).order_by('-timestamp')[:PER_GROUP]
    return [{
        'title': (row.suggestion or row.disease_name or '（无内容）')[:60],
        'subtitle': f'#{row.id} · {row.status}',
        'url': f'/admin/feedback?search={keyword}',
    } for row in rows]


def _post_items(keyword: str) -> list[dict]:
    from .models_forum import Post

    rows = Post.active.filter(
        Q(title__icontains=keyword) | Q(content__icontains=keyword),
    ).order_by('-created_at')[:PER_GROUP]
    return [{
        'title': row.title[:60],
        'subtitle': f'{row.author.username if row.author else "?"} · {row.status}',
        'url': f'/admin/content?tab=posts&search={keyword}',
    } for row in rows]


def _pest_items(keyword: str) -> list[dict]:
    from .models import PestInfo

    rows = PestInfo.objects.filter(
        Q(name__icontains=keyword) | Q(english_identifier__icontains=keyword),
    ).order_by('id')[:PER_GROUP]
    return [{
        'title': row.name,
        'subtitle': row.english_identifier or '',
        'url': f'/admin/pests?search={keyword}',
    } for row in rows]


def _news_items(keyword: str) -> list[dict]:
    from .models import News

    rows = News.objects.filter(title__icontains=keyword).order_by('-created_at')[:PER_GROUP]
    return [{
        'title': row.title[:60],
        'subtitle': '已发布' if getattr(row, 'is_published', False) else '草稿',
        'url': f'/admin/news?search={keyword}',
    } for row in rows]


class AdminGlobalSearchView(APIView):
    """`GET /api/admin/search/?q=关键字` —— 命令面板的数据源（第 576 批）。"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        keyword = (request.query_params.get('q') or '').strip()
        if len(keyword) < MIN_KEYWORD:
            return Response({'q': keyword, 'groups': [], 'total': 0,
                             'detail': f'请至少输入 {MIN_KEYWORD} 个字符'})

        user = request.user
        groups = []

        def add(key, label, items, url):
            if items:
                groups.append({'key': key, 'label': label, 'items': items, 'more_url': url})

        # —— 按权限决定"查不查"，不是查完再藏 ——
        if has_capability(user, CAP_USER_ADMIN):
            add('users', '用户', _user_items(keyword), '/admin/users')

        if has_capability(user, CAP_CONTENT):
            if has_content_module(user, MODULE_FEEDBACK):
                add('feedback', '反馈', _feedback_items(keyword), '/admin/feedback')
            if has_content_module(user, MODULE_FORUM) or has_content_module(user, MODULE_REVIEW):
                add('posts', '帖子', _post_items(keyword), '/admin/content?tab=posts')
            if has_content_module(user, MODULE_PESTS):
                add('pests', '病害百科', _pest_items(keyword), '/admin/pests')
            if has_content_module(user, MODULE_NEWS):
                add('news', '新闻', _news_items(keyword), '/admin/news')

        total = sum(len(group['items']) for group in groups)
        # 总量封顶：只截断尾部，保证第一组完整（用户最常搜的就是人）
        if total > MAX_TOTAL:
            trimmed, remaining = [], MAX_TOTAL
            for group in groups:
                if remaining <= 0:
                    break
                keep = group['items'][:remaining]
                trimmed.append({**group, 'items': keep})
                remaining -= len(keep)
            groups = trimmed
            total = MAX_TOTAL

        return Response({
            'q': keyword,
            'groups': groups,
            'total': total,
            'can_search_users': has_capability(user, CAP_USER_ADMIN),
            'generated_at': None,
        })
