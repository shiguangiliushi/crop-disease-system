"""静态资源不能被"强制 https"301 回自己（第 557 批续（二））。

## 线上症状

`https://<域名>/static/admin/css/base.css` 返回 **301**，而 Location 是
**同一个地址** —— 浏览器无限循环，Django admin 的样式一直是坏的。

## 根因

nginx 的 `location /static/` 转发时没带 `X-Forwarded-Proto`（相邻的 `/admin/`
带了），于是 Django 把请求当成 http，`SECURE_SSL_REDIRECT` 又把它 301 回 https。

## 为什么改 Django 而不是改 nginx

线上那份 `deploy/nginx.conf` 是 skip-worktree 的机器配置（证书路径、域名、
upstream 都与模板不同），改它会在下次 `git merge` 时和上游变更反复冲突 ——
同一类坑这次已经在 Dockerfile 上踩过（见第 557 批续）。

静态文件是**公开的** CSS/JS，豁免"强制 https"没有安全代价；真正的
http→https 跳转应该在 nginx 的 80 端口块完成。
"""
from django.conf import settings
from django.test import TestCase, override_settings


class StaticRedirectExemptTests(TestCase):
    def test_static_prefix_is_exempt(self):
        self.assertIn(r'^static/', settings.SECURE_REDIRECT_EXEMPT)

    def test_static_request_is_not_redirected(self):
        # 打开强制 https（模拟线上），静态请求不应再被 301
        with override_settings(SECURE_SSL_REDIRECT=True, DEBUG=False):
            response = self.client.get('/static/admin/css/base.css')
        self.assertNotIn(response.status_code, (301, 302))

    def test_other_paths_still_redirect(self):
        # 豁免只针对静态：别的路径仍然要跳 https（否则守护形同虚设）
        with override_settings(SECURE_SSL_REDIRECT=True, DEBUG=False):
            response = self.client.get('/api/health/')
        self.assertEqual(response.status_code, 301)

class CorsProductionGuardTests(TestCase):
    """生产环境不能放开 CORS（第 625 批）。

    实测背景：生产 `.env` 里 `DJANGO_CORS_ALLOW_ALL=True` 留了很久，
    任意 Origin 都会拿到 `Access-Control-Allow-Origin: <该 Origin>` +
    `Access-Control-Allow-Credentials: true`。现在生产（DEBUG=False）一律走白名单。
    """

    def test_production_never_allows_all_origins(self):
        from crop_disease_backend.settings import _cors_allow_all

        self.assertFalse(_cors_allow_all(False, 'True'))
        self.assertFalse(_cors_allow_all(False, '1'))
        self.assertFalse(_cors_allow_all(False, None))

    def test_development_keeps_convenience_default(self):
        from crop_disease_backend.settings import _cors_allow_all

        self.assertTrue(_cors_allow_all(True, None))
        self.assertFalse(_cors_allow_all(True, 'False'))

    def test_allowlist_is_not_empty(self):
        # 放开被关掉之后白名单是唯一放行依据；默认值至少包含本地开发源，
        # 生产由 DJANGO_CORS_ALLOWED_ORIGINS 注入站点域名（见 .env.production.example）
        from django.conf import settings

        self.assertTrue(settings.CORS_ALLOWED_ORIGINS,
                        'CORS 白名单为空会让前端同域外的正常调用也失败')
