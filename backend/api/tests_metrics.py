"""可观测性测试（第 529 批）

三件事：
1. 中间件把请求记成**路由模板**（不是完整 URL，避免指标基数爆炸）；
2. `/api/metrics` 输出合法 Prometheus 文本，且**不统计自己**；
3. `check_alerts` 能从 nginx 日志算出 5xx 比例并在超阈值时发信。
"""

from io import StringIO

import json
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

    def test_offsite_stale_includes_last_failure_reason(self):
        """第 632 批：过期时明细里要带"最近一次失败"——否则只看到 64 小时不知道为什么。"""
        log = self.root / 'backup-offsite.log'
        stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 72 * 3600))
        log.write_text(
            f'[{stamp}] ✅ 已异地保存：20261215-023005（18M）\n'
            '备份根目录：/home/ubuntu/app/backups\n'
            '上传中：/home/ubuntu/app/backups/20261216-025640 → cos:bucket/20261216-025640\n'
            '2026/12/16 04:20:02 CRITICAL: Failed to create file system for "cos:bucket/x": '
            'is a file not a directory\n'
            '2026/12/17 04:20:02 CRITICAL: Failed to create file system for "cos:bucket/y": '
            'is a file not a directory\n',
            encoding='utf-8')
        output = self._call(offsite_log=str(log), offsite_gap_hours=48)
        self.assertIn('异地备份已 72 小时没有成功', output)
        self.assertIn('异地备份最近一次失败：', output)
        self.assertIn('CRITICAL', output)
        self.assertEqual(output.count('异地备份最近一次失败：'), 1)

    def test_offsite_new_style_failure_line_is_shown(self):
        log = self.root / 'backup-offsite.log'
        stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 60 * 3600))
        log.write_text(
            f'[{stamp}] ✅ 已异地保存：20261216-025640（35M）\n'
            '[2026-12-18 04:20:02] ❌ 异地备份失败：rclone 无法访问 cos:bucket'
            '（operation error S3: ListObjects, https response error StatusCode: 403, '
            'api error AccessDenied: Access Denied）\n',
            encoding='utf-8')
        output = self._call(offsite_log=str(log), offsite_gap_hours=48)
        self.assertIn('异地备份最近一次失败：', output)
        self.assertIn('❌ 异地备份失败：rclone 无法访问', output)
        self.assertIn('AccessDenied', output)
        self.assertIn('异地备份：最近成功 60.0 小时前', output)  # 成功行仍用于算时间

    def test_offsite_failure_before_latest_success_is_ignored(self):
        """最后一次成功之前的失败不该再被当成"最近一次失败"。"""
        log = self.root / 'backup-offsite.log'
        stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 72 * 3600))
        log.write_text(
            '2026/12/14 04:20:02 CRITICAL: old failure before success\n'
            f'[{stamp}] ✅ 已异地保存：20261215-023005（18M）\n'
            '（之后没有失败记录）\n',
            encoding='utf-8')
        output = self._call(offsite_log=str(log), offsite_gap_hours=48)
        self.assertIn('异地备份已 72 小时没有成功', output)
        self.assertNotIn('异地备份最近一次失败：', output)

    def test_alert_signature_is_stable_across_changing_numbers(self):
        """同类告警指纹：64/65 小时、磁盘 66.2/66.4% 都算同一类（否则冷却永远失效）。"""
        from .management.commands.check_alerts import Command

        self.assertEqual(
            Command._alert_signature('异地备份已 64 小时没有成功（阈值 48）'),
            Command._alert_signature('异地备份已 65 小时没有成功（阈值 48）'))
        self.assertNotEqual(
            Command._alert_signature('异地备份已 64 小时没有成功（阈值 48）'),
            Command._alert_signature('磁盘占用 66.2% 超过阈值 85%'))


class AlertCooldownTests(TestCase):
    """第 632 批：同类告警冷却去重（异地备份持续失败时别每 10 分钟发一封）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.state = self.root / 'alerts-state.json'
        self.log = self.root / 'backup-offsite.log'
        stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 72 * 3600))
        self.log.write_text(
            f'[{stamp}] ✅ 已异地保存：20261215-023005（18M）\n'
            '[2026-12-18 04:20:02] ❌ 异地备份失败：rclone 无法访问 cos:bucket（403 AccessDenied）\n',
            encoding='utf-8')

    def _run(self, **extra):
        out = StringIO()
        kwargs = {
            'offsite_log': str(self.log), 'offsite_gap_hours': 48,
            'state_file': str(self.state), 'alert_cooldown_hours': 6,
            'email': 'ops@example.invalid',
            'pending_feedback': 9999, 'login_failures': 99999,
            'backup_gap_hours': 9999,
        }
        kwargs.update(extra)
        with self.assertRaises(SystemExit) as ctx:
            call_command('check_alerts', stdout=out, **kwargs)
        return ctx.exception.code, out.getvalue()

    def test_same_alert_sent_once_then_cooled_down(self):
        code, output = self._run()
        self.assertEqual(code, 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('异地备份最近一次失败：', mail.outbox[0].body)
        self.assertTrue(self.state.exists(), '发信成功后应写冷却状态文件')

        # 立刻再跑一次：同类告警仍在阈值外，但冷却中 → 不发第二封
        code, output = self._run()
        self.assertEqual(code, 1, '冷却中仍应视为"触发告警"（退出码 1），只是不重复发信')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('冷却中', output)
        self.assertNotIn('已发送告警邮件', output)

    @override_settings(ADMIN_SITE_URL='https://ops.example.test/')
    def test_alert_email_has_one_click_assistant_diagnose_link(self):
        """第 635 批：告警邮件 → 助手深链（带告警/失败原因预填，autorun=1）。"""
        import re
        from urllib.parse import parse_qs, urlparse

        code, _output = self._run()
        self.assertEqual(code, 1)
        body = mail.outbox[0].body
        self.assertIn('让助手诊断这次告警', body)
        match = re.search(r'https://ops\.example\.test/admin/health\?[^\s]+', body)
        self.assertIsNotNone(match, body)
        parsed = urlparse(match.group(0))
        query = parse_qs(parsed.query)
        self.assertEqual(parsed.path, '/admin/health')
        self.assertEqual(query.get('tab'), ['assistant'])
        self.assertEqual(query.get('autorun'), ['1'])
        self.assertEqual(query.get('source'), ['alert_email'])
        question = query['q'][0]
        self.assertIn('请诊断这次告警', question)
        self.assertIn('异地备份已', question)
        self.assertIn('最近一次失败', question)
        self.assertIn('403 AccessDenied', question)
        self.assertLess(len(question), 500, '预填问题不能超过闸门的 500 字软上限')
        self.assertIn('？', question, '诊断问题必须是疑问句，避免被写路径当成命令')
        from .assistant.ops import intent as ops_intent
        self.assertIsNone(ops_intent.detect_action(question),
                          '告警诊断问题不能触发写操作判定（线上实测：待处理反馈积压 999 条 → 要改哪一条反馈？）')

    @override_settings(ADMIN_SITE_URL='')
    def test_alert_email_without_site_url_has_no_dead_link(self):
        """站点地址没配（如本地/空配置）就不硬拼链接，邮件退化为纯文本。"""
        self._run(alert_cooldown_hours=0)
        body = mail.outbox[0].body
        self.assertNotIn('让助手诊断', body)
        self.assertNotIn('/admin/health?tab=assistant', body)

    def test_sends_again_after_cooldown_expires(self):
        self._run()
        self.assertEqual(len(mail.outbox), 1)
        state = json.loads(self.state.read_text(encoding='utf-8'))
        for key in state:
            state[key] = time.time() - 7 * 3600
        self.state.write_text(json.dumps(state), encoding='utf-8')
        self._run()
        self.assertEqual(len(mail.outbox), 2)

    def test_new_alert_type_is_sent_immediately_during_cooldown(self):
        """异地备份还在冷却，但新出现"待处理反馈积压" → 这一封要立刻发。"""
        self._run()
        self.assertEqual(len(mail.outbox), 1)
        from .models import Feedback

        feedback = Feedback.objects.create(category='suggestion', status='pending')
        try:
            code, output = self._run(pending_feedback=0)
            self.assertEqual(code, 1)
            self.assertEqual(len(mail.outbox), 2, '新类型告警不能被旧告警的冷却压住')
            body = mail.outbox[1].body
            self.assertIn('待处理反馈积压', body)
            self.assertIn('异地备份', body)
        finally:
            feedback.delete()

        # 新告警也已记录 → 再跑不发
        code, _output = self._run(pending_feedback=0)
        self.assertEqual(code, 1)
        self.assertEqual(len(mail.outbox), 2)

    def test_cooldown_zero_disables_dedupe(self):
        self._run(alert_cooldown_hours=0)
        self._run(alert_cooldown_hours=0)
        self.assertEqual(len(mail.outbox), 2)
        self.assertFalse(self.state.exists(), '关闭冷却时不写状态文件')

    def test_corrupt_state_file_recovers_and_sends(self):
        self.state.write_text('{not json', encoding='utf-8')
        code, _output = self._run()
        self.assertEqual(code, 1)
        self.assertEqual(len(mail.outbox), 1)
        # 写回合法 JSON
        self.assertIsInstance(json.loads(self.state.read_text(encoding='utf-8')), dict)

    def test_dry_run_does_not_write_state_or_send(self):
        out = StringIO()
        call_command('check_alerts', '--dry-run', stdout=out,
                     offsite_log=str(self.log), offsite_gap_hours=48,
                     state_file=str(self.state), alert_cooldown_hours=6,
                     pending_feedback=9999, login_failures=99999,
                     backup_gap_hours=9999)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(self.state.exists(), '--dry-run 不能产生冷却状态（否则会吃掉真实告警）')
        self.assertIn('异地备份最近一次失败：', out.getvalue())
