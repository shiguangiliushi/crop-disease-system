"""恢复"限期停用已到期"的账号（第 567 批）。

    python manage.py restore_suspended

列表接口已经会顺带恢复，这个命令是给 cron 兜底用的（列表不常打开的生产环境）。
输出恢复了几个账号，便于日志核对。
"""

from django.core.management.base import BaseCommand

from ...views_user import _restore_expired_suspensions


class Command(BaseCommand):
    help = '恢复限期停用已到期的账号'

    def handle(self, *args, **options):
        count = _restore_expired_suspensions()
        self.stdout.write(f'已恢复 {count} 个到期停用的账号')