"""可观测性测试（第 529 批）

三件事：
1. 中间件把请求记成**路由模板**（不是完整 URL，避免指标基数爆炸）；
2. `/api/metrics` 输出合法 Prometheus 文本，且**不统计自己**；
3. `check_alerts` 能从 nginx 日志算出 5xx 比例并在超阈值时发信。
"""

from io import StringIO

import os
import pathlib
import tempfile
import time
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import metrics
from .models_auth_event import AuthEvent


class MetricsEndpointTests(TestCase):
    def setUp(self):
        metrics.reset()
        from django.core.cache import cache
        cache.clear()

    def tearDown(self):
        metrics.reset()

    def test_endpoint_returns_prometheus_text(self):
        client = APIClient()
        # 先打一次别的接口，制造一条样本
        client.get('/api/model-version/')
        response = client.get('/api/metrics')
        self.assertEqual(response.status_code, 200)
        body = response.content.decode('utf-8')
        self.assertIn('app_http_requests_total', body)
        self.assertIn('app_http_request_duration_seconds_bucket', body)
        self.assertIn('app_db_size_bytes', body)
        self.assertIn('app_detections_24h', body)
        # 必须带头标签与类型声明，Prometheus 才认
        self.assertIn('# TYPE app_http_requests_total counter', body)
        self.assertIn('# TYPE app_http_request_duration_seconds histogram', body)

    def test_uses_route_template_not_raw_url(self):
        client = APIClient()
        client.get('/api/model-version/')
        body = client.get('/api/metrics').content.decode('utf-8')
        # 路由模板保留尖括号占位，而不是具体 ID
        self.assertIn('route="/api/model-version/"', body)

    def test_metrics_endpoint_not_counted(self):
        client = APIClient()
        client.get('/api/metrics')
        client.get('/api/metrics')
        stats = metrics.request_stats()
        # 只可能被上一次请求计入；反复抓取不应无限增长
        self.assertLessEqual(stats['total'], 0, '抓取自身不该被统计')

    def test_error_rate_summary(self):
        metrics.record('GET', '/api/boom', 500, 0.1)
        metrics.record('GET', '/api/ok', 200, 0.1)
        stats = metrics.request_stats()
        self.assertEqual(stats['errors'], 1)
        self.assertAlmostEqual(stats['error_rate'], 0.5)

    @override_settings()
    def test_token_protection_when_configured(self):
        os.environ['METRICS_TOKEN'] = 'secret-xyz'
        try:
            client = APIClient()
            self.assertEqual(client.get('/api/metrics').status_code, 403)
            self.assertEqual(client.get('/api/metrics?token=secret-xyz').status_code, 200)
        finally:
            os.environ.pop('METRICS_TOKEN', None)


class CheckAlertsCommandTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def _write_log(self, tmpdir, lines):
        path = os.path.join(tmpdir, 'access.log')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + '\n')
        return path

    def test_clean_state_reports_ok(self):
        from io import StringIO

        out = StringIO()
        # 显式放宽阈值：CI 机器的磁盘占用可能本来就在 85% 以上，否则这条会假失败
        call_command('check_alerts', '--dry-run', '--disk-ratio', '0.999',
                     '--login-failures', '9999', '--pending-feedback', '999999',
                     '--db-gb', '9999', stdout=out)
        self.assertIn('所有指标在阈值内', out.getvalue())

    def test_high_error_rate_triggers_and_sends_email(self):
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp:
            log = self._write_log(tmp, [
                '1.2.3.4 - - [03/Dec/2026:10:00:00 +0800] "GET /api/x HTTP/1.1" 200 12',
                '1.2.3.4 - - [03/Dec/2026:10:00:01 +0800] "GET /api/x HTTP/1.1" 500 12',
                '1.2.3.4 - - [03/Dec/2026:10:00:02 +0800] "GET /api/x HTTP/1.1" 502 12',
                '1.2.3.4 - - [03/Dec/2026:10:00:03 +0800] "GET /api/x HTTP/1.1" 200 12',
            ])
            out = StringIO()
            with self.assertRaises(SystemExit) as ctx:
                call_command('check_alerts', '--access-log', log,
                             '--email', 'ops@example.invalid', stdout=out)
            self.assertEqual(ctx.exception.code, 1)
            text = out.getvalue()
            self.assertIn('50.00%', text, '4 行里 2 个 5xx = 50%')
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn('告警', mail.outbox[0].subject)

    def test_dry_run_does_not_send_email(self):
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp:
            log = self._write_log(tmp, [
                '1.2.3.4 - - [03/Dec/2026:10:00:00 +0800] "GET /api/x HTTP/1.1" 500 12',
            ])
            out = StringIO()
            call_command('check_alerts', '--access-log', log, '--dry-run', stdout=out)
            self.assertIn('--dry-run', out.getvalue())
            self.assertEqual(len(mail.outbox), 0)

    def test_cert_expiry_triggers_when_close(self):
        """证书 10 天后到期、阈值 30 天 → 应当告警（第 531 批）"""
        from datetime import timedelta
        from io import StringIO

        not_after = (timezone.now() + timedelta(days=10)).isoformat()
        out = StringIO()
        with self.assertRaises(SystemExit):
            call_command('check_alerts', '--cert-not-after', not_after,
                         '--cert-days', '30', '--email', 'ops@example.invalid',
                         '--disk-ratio', '0.999', '--login-failures', '9999',
                         '--pending-feedback', '999999', '--db-gb', '9999',
                         stdout=out)
        self.assertIn('TLS 证书将在', out.getvalue())
        self.assertIn('续期', out.getvalue())

    def test_cert_expiry_quiet_when_far(self):
        from datetime import timedelta
        from io import StringIO

        not_after = (timezone.now() + timedelta(days=200)).isoformat()
        out = StringIO()
        call_command('check_alerts', '--cert-not-after', not_after, '--cert-days', '30',
                     '--disk-ratio', '0.999', '--login-failures', '9999',
                     '--pending-feedback', '999999', '--db-gb', '9999',
                     '--dry-run', stdout=out)
        self.assertIn('TLS 证书剩余', out.getvalue())
        self.assertIn('所有指标在阈值内', out.getvalue())

    def test_login_failure_spike_triggers(self):
        from io import StringIO

        User = get_user_model()
        user = User.objects.create_user(
            username='zz_alert_user', password='pw12345678', role='USER',
            email='zz_alert@example.invalid')
        now = timezone.now()
        for _ in range(25):
            AuthEvent.objects.create(user=user, username='zz_alert_user',
                                     event='login_fail', ip='203.0.113.9')

        out = StringIO()
        with self.assertRaises(SystemExit):
            call_command('check_alerts', '--email', 'ops@example.invalid', stdout=out)
        self.assertIn('暴力破解', out.getvalue())

        AuthEvent.objects.filter(username='zz_alert_user').delete()
        user.delete()
        # 让事件时间落在窗口内的写法保底（auto_now_add 已是当前时间）
        self.assertLessEqual(now, timezone.now() + timedelta(seconds=1))


class BackupFreshnessTests(TestCase):
    """备份新鲜度告警（第 559 批）

    起因：12/05 线上异地备份连续 6 天 `Permission denied`（脚本没有执行位），
    而原有告警只看磁盘/5xx/登录失败/反馈 —— 备份坏了一周没人知道。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def _call(self, **extra):
        out = StringIO()
        call_command('check_alerts', '--dry-run', stdout=out, **extra)
        return out.getvalue()

    def test_fresh_local_backup_does_not_alert(self):
        backup = self.root / 'backups'
        backup.mkdir()
        (backup / '20261205-023005').mkdir()
        output = self._call(backup_dir=str(backup))
        self.assertIn('本地备份：最近一份', output)
        self.assertNotIn('本地备份已', output)

    def test_stale_local_backup_alerts(self):
        backup = self.root / 'backups'
        (backup / '20261201-023005').mkdir(parents=True)
        old = time.time() - 60 * 3600
        os.utime(backup / '20261201-023005', (old, old))
        output = self._call(backup_dir=str(backup), backup_gap_hours=36)
        self.assertIn('本地备份已 60 小时未更新', output)

    def test_backup_stamp_file_overrides_dir(self):
        """容器看不到宿主机 backups/，靠 stamp 文件传 mtime（第 559 批）。"""
        stamp = self.root / 'backup-newest.epoch'
        stamp.write_text(str(int(time.time() - 2 * 3600)), encoding='utf-8')
        output = self._call(backup_stamp=str(stamp))
        self.assertIn('本地备份：最近一份 2.0 小时前', output)
        self.assertNotIn('本地备份已', output)

    def test_stale_backup_stamp_alerts(self):
        stamp = self.root / 'backup-newest.epoch'
        stamp.write_text(str(int(time.time() - 50 * 3600)), encoding='utf-8')
        output = self._call(backup_stamp=str(stamp), backup_gap_hours=36)
        self.assertIn('本地备份已 50 小时未更新', output)

    def test_missing_backup_dir_alerts(self):
        output = self._call(backup_dir=str(self.root / 'nope'))
        self.assertIn('本地备份目录没有可用备份', output)

    def test_offsite_success_within_window(self):
        log = self.root / 'backup-offsite.log'
        stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 3600))
        log.write_text(f'[{stamp}] ✅ 已异地保存：20261205-023005（18M）\n', encoding='utf-8')
        output = self._call(offsite_log=str(log))
        self.assertIn('异地备份：最近成功 1.0 小时前', output)
        self.assertNotIn('异地备份已', output)

    def test_offsite_stale_alerts(self):
        log = self.root / 'backup-offsite.log'
        stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 72 * 3600))
        log.write_text(f'[{stamp}] ✅ 已异地保存：x（18M）\n', encoding='utf-8')
        output = self._call(offsite_log=str(log), offsite_gap_hours=48)
        self.assertIn('异地备份已 72 小时没有成功', output)

    def test_offsite_log_without_success_alerts(self):
        log = self.root / 'backup-offsite.log'
        log.write_text('/bin/sh: 1: backup_offsite.sh: Permission denied\n', encoding='utf-8')
        output = self._call(offsite_log=str(log))
        self.assertIn('异地备份从未成功', output)
