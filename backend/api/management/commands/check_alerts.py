"""告警自检：错误率、磁盘、登录失败、待处理反馈、DB 大小、证书到期。

    python manage.py check_alerts --access-log /var/log/nginx/access.log --dry-run

超阈值汇总成一封邮件（发到 `settings.ALERT_EMAIL`），退出码 1；
环境问题（找不到日志、容器未运行）退出 2。

信号全部取自**真实数据源**：nginx 日志、数据库、宿主机 openssl 传入的证书到期时间。
不读 `/api/metrics` 的内存计数 —— 那是另一个进程，永远是 0。
"""

import os
import re
import time
from pathlib import Path
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

#: nginx 默认 combined 格式里的状态码字段：`"GET /x HTTP/1.1" 200 1234`
STATUS_RE = re.compile(r'"\s+(\d{3})\s+\d+')


class Command(BaseCommand):
    help = '检查错误率/磁盘/登录失败等阈值，超限时发邮件告警'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只打印，不发邮件、不设退出码')
        parser.add_argument('--access-log', default='', help='nginx access log 路径（不传则跳过错误率检查）')
        parser.add_argument('--tail-lines', type=int, default=5000, help='只分析日志尾部 N 行（默认 5000）')
        parser.add_argument('--error-rate', type=float, default=0.05, help='5xx 比例阈值（默认 0.05）')
        parser.add_argument('--disk-ratio', type=float, default=0.85, help='磁盘占用阈值（默认 0.85）')
        parser.add_argument('--login-failures', type=int, default=20, help='10 分钟内登录失败阈值（默认 20）')
        parser.add_argument('--pending-feedback', type=int, default=50, help='待处理反馈阈值（默认 50）')
        parser.add_argument('--db-gb', type=float, default=2.0, help='数据库大小阈值（GB，默认 2）')
        # 第 559 批：备份是"安静的故障"——坏了没人报错。12/05 线上就是异地备份
        # 连续 6 天 Permission denied，而告警里没有任何一条能发现它。
        parser.add_argument('--backup-stamp', default='',
                            help='最新本地备份的 mtime（epoch 秒）文件；宿主机写好，容器只读它')
        parser.add_argument('--backup-dir', default='', help='本地备份目录（容器内可见时才用）')
        parser.add_argument('--backup-gap-hours', type=float, default=36.0,
                            help='本地备份超过多少小时未更新算过期（默认 36，每日 02:30 跑）')
        parser.add_argument('--offsite-log', default='', help='异地备份日志路径（不传则跳过）')
        parser.add_argument('--offsite-gap-hours', type=float, default=48.0,
                            help='异地备份超过多少小时没有成功记录算过期（默认 48）')
        parser.add_argument('--email', default='', help='收件人；不传则用 settings.ALERT_EMAIL')
        parser.add_argument('--cert-not-after', default='',
                            help='TLS 证书到期时间（ISO 8601）。宿主机用 openssl 读出后传进来 —— '
                                 'backend 容器里没有证书文件，所以不在这里读')
        parser.add_argument('--cert-days', type=float, default=30.0,
                            help='证书剩余天数阈值（默认 30 天）')

    # ── 各信号的采集 ──────────────────────────────────────────────────────
    def _error_rate(self, path, tail_lines):
        if not path:
            return None
        if not os.path.exists(path):
            return {'error': f'日志不存在：{path}'}
        total = errors = 0
        try:
            # 尾部 N 行：文件可能很大，读全量不现实
            with open(path, 'rb') as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                chunk = min(size, 4 * 1024 * 1024)  # 最多读尾部 4MB
                fh.seek(-chunk, os.SEEK_END)
                lines = fh.read().decode('utf-8', 'ignore').splitlines()[-tail_lines:]
        except OSError as exc:
            return {'error': f'读日志失败：{exc}'}

        for line in lines:
            match = STATUS_RE.search(line)
            if not match:
                continue
            total += 1
            if match.group(1).startswith('5'):
                errors += 1
        if total == 0:
            return {'error': '日志里没解析到请求行（格式不对？）'}
        return {'total': total, 'errors': errors, 'rate': errors / total}

    def _disk(self):
        media = str(getattr(settings, 'MEDIA_ROOT', '') or '.')
        try:
            if hasattr(os, 'statvfs'):
                usage = os.statvfs(media)
                total = usage.f_blocks * usage.f_frsize
                free = usage.f_bavail * usage.f_frsize
            else:  # Windows 开发机
                import shutil

                usage = shutil.disk_usage(media)
                total, free = usage.total, usage.free
        except OSError as exc:
            return {'error': str(exc)}
        return {'ratio': (total - free) / total if total else 0.0,
                'free_gb': free / (1024 ** 3)}

    def _login_failures(self):
        from api.models_auth_event import AuthEvent

        cutoff = timezone.now() - timedelta(minutes=10)
        return AuthEvent.objects.filter(event='login_fail', created_at__gte=cutoff).count()

    def _pending_feedback(self):
        from api.models import Feedback

        return Feedback.objects.filter(status='pending').count()

    def _db_size_gb(self):
        db = settings.DATABASES.get('default', {})
        if 'sqlite3' not in str(db.get('ENGINE', '')):
            return None
        path = str(db.get('NAME') or '')
        if path and os.path.exists(path):
            return os.path.getsize(path) / (1024 ** 3)
        return None

    # ── 主流程 ────────────────────────────────────────────────────────────
    def _backup_age_hours(self, directory):
        """最新一份本地备份的"年龄"（小时）；目录不存在或无备份返回 None。"""
        if not directory:
            return None
        root = Path(directory)
        if not root.is_dir():
            return None
        entries = [p for p in root.iterdir() if p.is_dir()]
        if not entries:
            return None
        newest = max(entries, key=lambda p: p.stat().st_mtime)
        return (time.time() - newest.stat().st_mtime) / 3600

    def _offsite_age_hours(self, log_path):
        """异地备份日志里最后一条成功记录距现在多少小时。

        为什么解析时间戳而不是看文件 mtime：失败也会写日志（mtime 一直在变），
        所以 mtime 只能证明"跑过"，不能证明"成功过"。这正是 12/05 那次
        6 天 Permission denied 没被发现的原因。
        """
        if not log_path:
            return None
        path = Path(log_path)
        if not path.is_file():
            return None
        pattern = re.compile(r'\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\].*已异地保存')
        last = None
        for line in path.read_text(encoding='utf-8', errors='ignore').splitlines():
            match = pattern.search(line)
            if match:
                last = match.group(1)
        if not last:
            return None
        try:
            stamp = time.mktime(time.strptime(last, '%Y-%m-%d %H:%M:%S'))
        except ValueError:
            return None
        return (time.time() - stamp) / 3600

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        alerts = []
        lines = []

        error_stats = self._error_rate(options['access_log'], options['tail_lines'])
        if error_stats:
            if 'error' in error_stats:
                lines.append(f'5xx 比例：跳过（{error_stats["error"]}）')
            else:
                rate = error_stats["rate"]
                lines.append(
                    f'5xx 比例：{rate:.2%}（{error_stats["errors"]}/{error_stats["total"]} 行，'
                    f'阈值 {options["error_rate"]:.0%}）')
                if rate > options['error_rate']:
                    alerts.append(f'5xx 比例 {rate:.2%} 超过阈值 {options["error_rate"]:.0%}')

        disk = self._disk()
        if 'error' in disk:
            lines.append(f'磁盘：检查失败（{disk["error"]}）')
        else:
            lines.append(f'磁盘占用：{disk["ratio"]:.1%}（剩余 {disk["free_gb"]:.1f} GB，'
                         f'阈值 {options["disk_ratio"]:.0%}）')
            if disk['ratio'] > options['disk_ratio']:
                alerts.append(f'磁盘占用 {disk["ratio"]:.1%} 超过阈值 {options["disk_ratio"]:.0%}')

        failures = self._login_failures()
        lines.append(f'登录失败（10 分钟）：{failures} 次（阈值 {options["login_failures"]}）')
        if failures > options['login_failures']:
            alerts.append(f'10 分钟内登录失败 {failures} 次（可能是暴力破解）')

        pending = self._pending_feedback()
        lines.append(f'待处理反馈：{pending} 条（阈值 {options["pending_feedback"]}）')
        if pending > options['pending_feedback']:
            alerts.append(f'待处理反馈积压 {pending} 条')

        # ── 备份新鲜度（第 559 批）────────────────────────────────────
        # 起因：12/05 线上异地备份连续 6 天 `Permission denied`（脚本没有执行位），
        # 而原有告警只看磁盘/5xx/登录失败/反馈 —— 备份坏了整整一周没人知道。
        # 这两项把"备份有没有在跑成功"也变成告警信号。
        # 容器里通常看不到宿主机的 backups/ 目录，所以由 run_alerts.sh 在宿主机上
        # 算出"最新备份的 mtime"，写成 epoch 文件再传进来 —— 只读一个数字，
        # 不需要给容器挂载整个备份目录。
        stamp_path = (options.get('backup_stamp') or '').strip()
        backup_age = None
        if stamp_path:
            try:
                backup_age = (time.time() - float(Path(stamp_path).read_text().strip())) / 3600
            except (OSError, ValueError):
                backup_age = None
        else:
            backup_age = self._backup_age_hours((options.get('backup_dir') or '').strip())
        if backup_age is None:
            if stamp_path or (options.get('backup_dir') or '').strip():
                lines.append('本地备份：目录不存在或没有备份（算过期）')
                alerts.append('本地备份目录没有可用备份')
        else:
            lines.append(f'本地备份：最近一份 {backup_age:.1f} 小时前'
                         f'（阈值 {options["backup_gap_hours"]:.0f} 小时）')
            if backup_age > options['backup_gap_hours']:
                alerts.append(
                    f'本地备份已 {backup_age:.0f} 小时未更新（阈值 {options["backup_gap_hours"]:.0f}）')

        offsite_age = self._offsite_age_hours((options.get('offsite_log') or '').strip())
        if (options.get('offsite_log') or '').strip():
            if offsite_age is None:
                lines.append('异地备份：日志里没有成功记录（算过期）')
                alerts.append('异地备份从未成功（日志无“已异地保存”）')
            else:
                lines.append(f'异地备份：最近成功 {offsite_age:.1f} 小时前'
                             f'（阈值 {options["offsite_gap_hours"]:.0f} 小时）')
                if offsite_age > options['offsite_gap_hours']:
                    alerts.append(
                        f'异地备份已 {offsite_age:.0f} 小时没有成功（阈值 {options["offsite_gap_hours"]:.0f}）')

        # ── 证书到期（第 531 批）──────────────────────────────────────
        # 为什么由宿主机传进来：证书在 `deploy/certs/`，backend 容器没挂载；
        # `run_alerts.sh` 用 openssl 读 notAfter 后通过参数传入，判断逻辑仍留在一处。
        cert_raw = (options.get('cert_not_after') or '').strip()
        if cert_raw:
            from django.utils.dateparse import parse_datetime

            not_after = parse_datetime(cert_raw)
            if not_after is None:
                lines.append(f'证书到期：参数无法解析（{cert_raw}）')
            else:
                if timezone.is_naive(not_after):
                    not_after = timezone.make_aware(not_after, timezone.utc)
                days_left = (not_after - timezone.now()).total_seconds() / 86400
                lines.append(
                    f'TLS 证书剩余：{days_left:.1f} 天（到期 {not_after:%Y-%m-%d}，'
                    f'阈值 {options["cert_days"]:.0f} 天）')
                if days_left < options['cert_days']:
                    alerts.append(
                        f'TLS 证书将在 {days_left:.0f} 天后到期（{not_after:%Y-%m-%d}），请尽快续期')

        db_gb = self._db_size_gb()
        if db_gb is not None:
            lines.append(f'数据库大小：{db_gb:.2f} GB（阈值 {options["db_gb"]:.1f} GB）')
            if db_gb > options['db_gb']:
                alerts.append(f'数据库 {db_gb:.2f} GB 超过阈值，考虑归档历史记录')

        self.stdout.write('\n'.join(lines))

        if not alerts:
            self.stdout.write(self.style.SUCCESS('✅ 所有指标在阈值内'))
            return

        self.stdout.write(self.style.WARNING('⚠️ 触发告警：'))
        for item in alerts:
            self.stdout.write(f'  · {item}')

        if dry_run:
            self.stdout.write('（--dry-run：未发送邮件）')
            return

        recipient = options['email'] or getattr(settings, 'ALERT_EMAIL', '')
        if not recipient:
            self.stdout.write(self.style.WARNING('没有配置收件人（--email 或 settings.ALERT_EMAIL），只写日志'))
            return

        from django.core.mail import send_mail

        try:
            send_mail(
                subject='[作物病害系统] 告警：' + alerts[0][:40],
                message='检查时间：' + timezone.localtime().strftime('%Y-%m-%d %H:%M:%S') + '\n\n'
                        + '\n'.join(f'· {item}' for item in alerts)
                        + '\n\n明细：\n' + '\n'.join(lines),
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                recipient_list=[recipient],
                fail_silently=False,
            )
            self.stdout.write(self.style.SUCCESS(f'已发送告警邮件到 {recipient}'))
        except Exception as exc:  # noqa: BLE001 - 发信失败要能被 cron 看到
            self.stderr.write(self.style.ERROR(f'告警邮件发送失败：{exc}'))
            raise SystemExit(2) from exc

        raise SystemExit(1)
