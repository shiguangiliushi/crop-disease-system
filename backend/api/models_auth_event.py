"""
认证事件留存（第 509 批）
============================================================================

## 为什么单独一张表

《安全评估报告》要求"完整记录用户注册事件中的 IP、设备、时间戳等信息"，且
"日志留存不少于 6 个月"。而项目此前只有 `AdminAuditLog`（**管理操作**审计），
注册/登录这两种最关键的事件**什么都没留下** —— 出事时查不到"谁在什么时候
从哪个 IP 注册了这个账号"。

## 记录什么

| 字段 | 来源 | 说明 |
|---|---|---|
| `event` | 调用方 | register / login_ok / login_fail / login_locked / password_change / password_reset |
| `username` | 请求体或用户 | **快照**，账号被改后仍能追溯 |
| `ip` | `audit._client_ip()` | 与审计日志**同一口径**（XFF 最右值 → REMOTE_ADDR） |
| `user_agent` | `User-Agent` 头 | 截断 300 字符 |
| `device_id` | `X-Device-Id` 头或请求体的 `device` | 前端持久化 UUID / web / mobile |
| `detail` | 调用方 | 失败原因码等补充信息 |

## 关于 MAC 地址与端口

浏览器安全策略不允许网页读取本机 MAC，服务端也只能看到连接的对端 IP 与端口
（经过 docker/NAT 后端口已无意义）。所以这里**不记录 MAC/端口**，以
「IP + User-Agent + device_id」作为设备识别依据 —— 安全评估报告里也是这么写的。

## 留存

永久保留（不做自动清理）。单表行数增长可控：注册与登录是低频事件，
即使每天 100 次登录，一年也就 3.6 万行。
"""
from __future__ import annotations

from django.db import models


class AuthEvent(models.Model):
    """一次认证相关事件（注册 / 登录成功 / 登录失败 / 锁定 / 改密）。"""

    EVENT_CHOICES = (
        ('register', '注册'),
        ('login_ok', '登录成功'),
        ('login_fail', '登录失败'),
        ('login_locked', '账号锁定'),
        ('password_change', '修改密码'),
        ('password_reset', '重置密码'),
    )

    user = models.ForeignKey(
        'api.CustomUser', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='auth_events', verbose_name='用户',
    )
    #: 账号名**快照**：用户改名 / 注销后这一行仍能指认当时的账号
    username = models.CharField('账号（快照）', max_length=150, blank=True, default='')
    event = models.CharField('事件', max_length=20, choices=EVENT_CHOICES, db_index=True)
    ip = models.GenericIPAddressField('来源 IP', null=True, blank=True)
    user_agent = models.CharField('User-Agent', max_length=300, blank=True, default='')
    device_id = models.CharField('设备标识', max_length=64, blank=True, default='')
    detail = models.CharField('补充说明', max_length=200, blank=True, default='')
    created_at = models.DateTimeField('时间', auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = '认证事件'
        verbose_name_plural = verbose_name
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('event', 'created_at'), name='auth_event_type_time'),
            models.Index(fields=('username', 'created_at'), name='auth_event_user_time'),
        ]

    def __str__(self):
        return f'{self.get_event_display()} {self.username} @{self.created_at:%Y-%m-%d %H:%M}'
