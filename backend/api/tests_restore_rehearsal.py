"""只读恢复演练的测试（第 560 批）

用一份"手工造"的最小备份验证命令的判断逻辑——真实备份在服务器上，
测试里只需要证明：能打开、计数对得上、媒体包能解、坏文件会被判失败。
"""

import hashlib
import io
import json
import sqlite3
import tarfile
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

TABLES = {
    'api_customuser': 3,
    'api_detectionhistory': 5,
    'api_pestinfo': 2,
    'api_post': 4,
    'api_comment': 1,
    'api_feedback': 6,
    'api_news': 7,
}


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _make_backup(root: Path, *, break_db_sha: bool = False) -> Path:
    """造一份结构与真实备份一致的迷你备份。"""
    target = root / '20261205-000000'
    target.mkdir(parents=True)

    db = target / 'db.sqlite3'
    conn = sqlite3.connect(db)
    try:
        for table, rows in TABLES.items():
            conn.execute(f'CREATE TABLE {table} (id INTEGER PRIMARY KEY)')
            conn.executemany(
                f'INSERT INTO {table} (id) VALUES (?)', [(i + 1,) for i in range(rows)])
        conn.commit()
    finally:
        conn.close()

    media = target / 'media.tar.gz'
    with tarfile.open(media, 'w:gz') as tar:
        payload = b'hello-media'
        info = tarfile.TarInfo('detection_uploads/a.jpg')
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    (target / 'data.json').write_text('{"ok": true}', encoding='utf-8')

    manifest = {
        'format_version': 1,
        'created_at': '2026-12-05T00:00:00+00:00',
        'counts': {'users': TABLES['api_customuser'],
                   'detections': TABLES['api_detectionhistory'],
                   'pests': TABLES['api_pestinfo'],
                   'posts': TABLES['api_post'],
                   'comments': TABLES['api_comment'],
                   'feedback': TABLES['api_feedback'],
                   'news': TABLES['api_news']},
        'media': {'root': '/app/media', 'files': 1},
        'artifacts': {
            'db.sqlite3': {'bytes': db.stat().st_size, 'sha256': _sha(db)},
            'media.tar.gz': {'bytes': media.stat().st_size, 'sha256': _sha(media)},
        },
    }
    if break_db_sha:
        manifest['artifacts']['db.sqlite3']['sha256'] = '0' * 64
    (target / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return target


class RestoreRehearsalTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _run(self, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            call_command('restore_rehearsal', backup_root=str(self.root), **kwargs)
        return out.getvalue()

    def test_healthy_backup_passes(self):
        _make_backup(self.root)
        output = self._run()
        self.assertIn('SQLite integrity_check：ok', output)
        self.assertIn('媒体文件数与清单一致：1（清单 1）', output)
        self.assertIn('全部通过', output)

    def test_wrong_db_sha_fails(self):
        _make_backup(self.root, break_db_sha=True)
        with self.assertRaises(CommandError):
            self._run()

    def test_missing_backup_dir_raises(self):
        with self.assertRaises(CommandError):
            self._run()
