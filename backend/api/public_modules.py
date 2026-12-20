"""
公开内容模块的服务端开关（第 639 批）
============================================================================

## 为什么需要它

第 498 批给前端加了 `VITE_FEATURE_FORUM / VITE_FEATURE_NEWS / VITE_FEATURE_CONSULT`，
备案期间把论坛 / 新闻 / 专家咨询的**入口**隐藏了。但实测发现：前端开关是**构建期**变量，
后端 API 完全没有对应的门 —— 即使前台开关 false：

    GET /api/forums/boards/          → 200（匿名可读）
    GET /api/forums/posts/           → 200（匿名可读正文）
    GET /api/news/                   → 200（匿名可读）
    GET /api/consult/questions/      → 登录即可读

也就是说"前台隐藏"并不等于"关闭"。本模块补上服务端闸门：

- **开关**：`PUBLIC_FORUM_ENABLED` / `PUBLIC_NEWS_ENABLED` / `PUBLIC_CONSULT_ENABLED`
  （settings 里默认跟随 `DJANGO_DEBUG`：生产默认关闭、开发/测试默认开启；可显式覆盖）；
- **非管理员/非内容维护者**：模块关闭时访问相关公开 API → **404**（不暴露存在）；
- **管理员/内容维护者**不受影响，仍可进后台管理内容：
  - 论坛：`forum` 或 `review` 内容模块（或 Moderators 组）；
  - 新闻：`news` 内容模块；
  - 专家咨询：全权管理员（is_staff / is_superuser / role=ADMIN）。
- 开关**只**影响公开接口的访问，不删数据、不改序列化、不取代原有对象级权限；
  原本的登录/所有者/版主权限继续生效。

## 上线时怎么用

前端 `VITE_FEATURE_*` 与服务端 `PUBLIC_*_ENABLED` 要一起改：

| 模块 | 前端 | 后端 | 还需要 |
|---|---|---|---|
| 论坛 | `VITE_FEATURE_FORUM=true` 重新构建 | `PUBLIC_FORUM_ENABLED=true` 重启/重建 backend | 实名、评论审核、安全评估等（见 docs/公开模块开关与上线检查.md） |
| 新闻 | `VITE_FEATURE_NEWS=true` | `PUBLIC_NEWS_ENABLED=true` | 先清理外部来源存量 / 改定位为农技科普；新闻转载许可风险 |
| 专家咨询 | `VITE_FEATURE_CONSULT=true` | `PUBLIC_CONSULT_ENABLED=true` | 目前是公开问答（登录后可见），按公开交互内容处理 |

只改其中一边会出现"有入口没数据"或"前台关了 API 仍可读"的错觉，所以两处必须成对。
"""

from rest_framework import permissions
from rest_framework.exceptions import NotFound

from .capabilities import (
    MODULE_FORUM,
    MODULE_NEWS,
    MODULE_REVIEW,
    has_content_module,
)


def public_module_enabled(module: str) -> bool:
    """读取服务端模块开关；未知模块按关闭处理，避免拼写错误时默默放开。"""
    from django.conf import settings

    mapping = {
        'forum': 'PUBLIC_FORUM_ENABLED',
        'news': 'PUBLIC_NEWS_ENABLED',
        'consult': 'PUBLIC_CONSULT_ENABLED',
    }
    name = mapping.get(module)
    if not name:
        return False
    return bool(getattr(settings, name, True))


def can_bypass_public_module_gate(user, module: str) -> bool:
    """管理员 / 对应内容维护者可以继续访问（后台管理、审核、编辑要能用）。"""
    if not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_staff', False) or getattr(user, 'is_superuser', False):
        return True
    if getattr(user, 'role', None) == 'ADMIN':
        return True
    if module == 'forum':
        if has_content_module(user, MODULE_FORUM) or has_content_module(user, MODULE_REVIEW):
            return True
        try:
            return user.groups.filter(name='Moderators').exists()
        except Exception:  # noqa: BLE001 —— 权限判定不该因组查询异常而 500
            return False
    if module == 'news':
        return has_content_module(user, MODULE_NEWS)
    # 专家咨询没有独立的内容维护模块；关闭时只放行全权管理员
    return False


class PublicModulePermission(permissions.BasePermission):
    """模块关闭时对非管理/非维护者返回 404；模块开启时不做额外限制。"""

    module = None

    def has_permission(self, request, view):
        if can_bypass_public_module_gate(getattr(request, 'user', None), self.module):
            return True
        if public_module_enabled(self.module):
            return True
        raise NotFound()


class ForumModulePermission(PublicModulePermission):
    module = 'forum'


class NewsModulePermission(PublicModulePermission):
    module = 'news'


class ConsultModulePermission(PublicModulePermission):
    module = 'consult'
