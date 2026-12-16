"""
权限矩阵的只读接口（第 179 批）
================================================================================

    GET /api/admin/role-matrix/

给控制台"开通编辑员 / 改角色"的对话框用：勾了哪几个模块，旁边就实时列出
"他能进哪几页、能做哪几件事" —— 授权的人不必凭记忆猜，也不会把"内容审核"
当成"新闻管理"勾错。

数据**不在这里重写**：直接调 `api/role_matrix.matrix_payload()`（与自查命令同一份）。
"""
from rest_framework import permissions
from drf_spectacular.types import OpenApiTypes  # 第 389 批
from drf_spectacular.utils import OpenApiResponse, extend_schema  # 第 389 批：OpenAPI 标注
from rest_framework.response import Response
from rest_framework.views import APIView

from .capabilities import CAP_USER_ADMIN, has_capability
from .role_matrix import matrix_payload


class AdminRoleMatrixView(APIView):
    """
    权限矩阵（只读）

    权限用 `USER_ADMIN` —— 与"能给人授权"的那档人**完全一致**：
    能勾模块的人本来就该知道每个模块是干什么的；看不到这一页的人也不需要它。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT, 204: None},
    )
    def get(self, request):
        if not has_capability(request.user, CAP_USER_ADMIN):
            return Response({'detail': '只有用户管理员可以查看权限矩阵'},
                            status=403)
        return Response(matrix_payload())


class AdminMyPermissionsView(APIView):
    """`GET /api/admin/my-permissions/` —— 当前账号的权限自查（第 575 批）。

    ## 为什么需要它
    编辑员打开后台会发现有些按钮是灰的、有些页面根本没有，却没有任何地方能解释
    "为什么"。把判定结果连同**原因**一起返回，比在文档里写一段矩阵更直接。

    ## 口径
    复用 `role_matrix` 的同一份数据（`MODULE_PAGES` / `CAPABILITY_PAGES` /
    `COMMON_PAGES` / `FULL_ADMIN_PAGES`）与 `capabilities` 的唯一判定函数 ——
    不重新发明一套，否则又会出现"页面说有权限、接口 403"。
    """

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        from .capabilities import (
            CAP_CONTENT,
            CONTENT_MODULES,
            MODULE_LABELS,
            content_modules_of,
            has_capability,
            is_full_admin,
        )
        from .role_matrix import (
            CAPABILITY_PAGES,
            COMMON_PAGES,
            FULL_ADMIN_PAGES,
            MODULE_PAGES,
            PAGE_LABEL_KEYS,
            module_functions,
        )

        user = request.user
        modules = list(content_modules_of(user) or [])

        #: 页面 → 能否访问 + 原因（原因会显示在"我的权限"页上）
        #:
        #: 第 588 批修两处"页面上看得见的错"：
        #:   ① **同一页被多档覆盖时重复出现**（`/admin/content` 由 review 与 forum 两个模块
        #:      各指一次；`/admin/health` 同时属于 BROADCAST 与全权管理员）。之前这里
        #:      自己重写了一遍循环、没去重，页面上就出现两行「内容管理」「manage.health」。
        #:   ② **原因只有中文**：英文界面上"需要「内容审核」模块"直接漏中文。
        #:      改为给结构化原因码（code + param），文案由前端 i18n 渲染。
        #:      `reason` 中文文本保留，给文档与旧调用方兜底。
        pages_by_path = {}

        def add_page(path, allowed, code='', param='', reason=''):
            item = pages_by_path.get(path)
            if item is None:
                pages_by_path[path] = {
                    'path': path,
                    'label_key': PAGE_LABEL_KEYS.get(path, ''),
                    'allowed': allowed,
                    'reason_code': '' if allowed else code,
                    'reason_param': '' if allowed else str(param),
                    'reason': '' if allowed else reason,
                }
                return
            # 同一页：任一路径给权限即算可访问（例如 BROADCAST 的「系统」页里能看到版块管理页签）
            if allowed:
                item['allowed'] = True
                item['reason_code'] = ''
                item['reason_param'] = ''
                item['reason'] = ''

        for path in COMMON_PAGES:
            add_page(path, True)

        for capability, paths in CAPABILITY_PAGES.items():
            for path in paths:
                allowed = has_capability(user, capability)
                add_page(path, allowed, 'capability', capability,
                         f'需要 {capability} 能力')

        for module, paths in MODULE_PAGES.items():
            for path in paths:
                allowed = module in modules
                add_page(path, allowed, 'module', module,
                         f'需要「{MODULE_LABELS.get(module, module)}」模块')

        for path in FULL_ADMIN_PAGES:
            allowed = is_full_admin(user)
            add_page(path, allowed, 'full_admin', '',
                     '仅全权管理员')

        pages = list(pages_by_path.values())

        return Response({
            'role': user.role,
            'role_display': user.get_role_display(),
            'is_full_admin': is_full_admin(user),
            'capabilities': [
                name for name in ('CONTENT', 'USER_ADMIN', 'BROADCAST')
                if has_capability(user, name)
            ],
            'content_modules': [
                {'key': key, 'label': MODULE_LABELS.get(key, key),
                 'functions': module_functions(key)}
                for key in modules
            ],
            'all_modules': [
                {'key': key, 'label': MODULE_LABELS.get(key, key)} for key in CONTENT_MODULES
            ],
            'pages': pages,
            'can_manage_users': has_capability(user, 'USER_ADMIN'),
            'can_broadcast': has_capability(user, 'BROADCAST'),
            'can_use_content': has_capability(user, CAP_CONTENT),
        })
