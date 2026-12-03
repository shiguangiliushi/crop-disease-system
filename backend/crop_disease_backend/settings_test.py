"""
测试专用设置（第 525 批）
============================================================================
为什么需要它：**完整测试套件在本机要跑 40 分钟以上**，CI 根本等不起。

慢的根因不是业务逻辑，而是 Django 默认的密码哈希（PBKDF2 + 60 万次迭代）。
本项目大量测试用 `User.objects.create_user(...)` 造账号，每一次都要真算一遍哈希 ——
一千多个用例里成千上万次哈希，时间全耗在这上面。

这里只做**测试期**的替换，生产设置一行不动：

    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

MD5 在测试里只用来"验证密码能过"，不涉及任何真实凭据；用它能把这部分开销压到
几乎为零。若某个用例**刻意**验证哈希算法（例如断言密码不是明文），它应当显式
`@override_settings(PASSWORD_HASHERS=[...])`，不受这里影响。

用法：

    DJANGO_SETTINGS_MODULE=crop_disease_backend.settings_test python manage.py test …

`manage.py` 会读环境变量，所以不需要改代码；CI 里就是这么用的。
"""

from .settings import *  # noqa: F401,F403

# 测试期用最快的哈希（见上面的说明）
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.MD5PasswordHasher',
]

# 测试期不真的发邮件（万一有用例触发找回密码流程）
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
# 注意：**不要**在这里设 AI_WARMUP_DISABLED=1。
# 有专门的用例（api.tests.ModelWarmupGuardTests）断言"gunicorn 进程要预热、
# manage.py 进程不预热"；把开关设成 1 会让这些用例必然失败。
# 跑测试时的 argv[0] 是 manage.py，本来就命中"不预热"分支，不需要额外干预。

# 缓存用本地内存，避免测试依赖 Redis（CI 上没有 Redis 服务）
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'test-settings',
    },
}
