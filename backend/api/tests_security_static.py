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
