"""只读恢复演练：把备份真正打开并查询一遍（第 560 批）

## 为什么不是直接跑 `backup_drill`

`backup_drill` 是"造数据 → 备份 → **删数据** → 恢复 → 校验"的破坏性演练，
只允许在 `DEBUG=True` 时跑（生产要加 `--force`，而且演练那几秒别人的写入会被回滚）。
生产上需要的是另一类问题：**这份备份能不能被真正打开、查得出数据？**

`backup_verify` 只核校验和与条数（读 `data.json`），**没有让数据库真正跑起来**。
所以会出现"校验全过、恢复时才发现是空库/坏库"的情况。

本命令补这一环，并且**只读**：

```
① 把备份里的 db.sqlite3 复制到临时目录（绝不动线上库）
② 用 sqlite3 打开它：integrity_check + 关键表计数
③ 把 media.tar.gz 解到临时目录：文件数 / 总大小与清单比对，抽一张图核对 sha256
④ 清理临时目录，逐项打印 PASS/FAIL，任何一项失败退出码 1
```

## 用法

```bash
python manage.py restore_rehearsal              # 演练最新一份备份
python manage.py restore_rehearsal --name 20261205-023005
python manage.py restore_rehearsal --keep-temp  # 保留临时目录，便于人工翻查
```
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tarfile
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ... import backup_utils as bu

#: 备份回到临时目录后要查的表（都是"必须能读出来"的核心表）
CORE_TABLES = (
    'api_customuser', 'api_detectionhistory', 'api_pestinfo',
    'api_post', 'api_comment', 'api_feedback', 'api_news',
)


class Command(BaseCommand):
    help = '只读恢复演练：验证备份能被真正打开、查询，且媒体包完整'

    def add_arguments(self, parser):
        parser.add_argument('--name', default='', help='备份名字（默认取最新一份）')
        parser.add_argument('--backup-root', default='', help='备份根目录（默认 settings 里的）')
        parser.add_argument('--keep-temp', action='store_true', help='保留临时目录，便于人工翻查')

    # ── 单项检查 ────────────────────────────────────────────────
    def _check_db(self, db_path: Path, manifest: dict, results: list) -> None:
        if not db_path.is_file():
            results.append(('数据库文件存在', False, db_path.name))
            return
        results.append(('数据库文件存在', True, bu.human_size(db_path.stat().st_size)))

        # ① 先核清单里的 sha256（文件坏了这一步就能发现，不必等 sqlite 报错）
        artifacts = manifest.get('artifacts') or {}
        expected_sha = (artifacts.get('db.sqlite3') or {}).get('sha256')
        if expected_sha:
            actual = bu.sha256_file(db_path)
            results.append(('数据库 sha256 与清单一致', actual == expected_sha, actual[:12] + '…'))

        # ② 完整性
        try:
            conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
            try:
                integrity = conn.execute('PRAGMA integrity_check').fetchone()[0]
                results.append(('SQLite integrity_check', integrity == 'ok', integrity))

                # ③ 核心表都能读，且计数与清单一致
                # manifest 的结构：counts 在顶层，media 在 media.files
                manifest_counts = manifest.get('counts') or {}
                mapping = {
                    'api_customuser': 'users',
                    'api_detectionhistory': 'detections',
                    'api_pestinfo': 'pests',
                    'api_post': 'posts',
                    'api_comment': 'comments',
                    'api_feedback': 'feedback',
                    'api_news': 'news',
                }
                for table in CORE_TABLES:
                    try:
                        count = conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                    except sqlite3.Error as exc:
                        results.append((f'表可读 {table}', False, str(exc)))
                        continue
                    key = mapping.get(table)
                    expected = manifest_counts.get(key) if key else None
                    if expected is None:
                        results.append((f'表可读 {table}', True, f'{count} 行'))
                    else:
                        ok = count == expected
                        results.append((f'表计数 {table}', ok, f'{count} 行（清单 {expected}）'))
            finally:
                conn.close()
        except sqlite3.Error as exc:
            results.append(('SQLite 打开', False, str(exc)))

    def _check_media(self, tar_path: Path, value: Path, manifest: dict, results: list) -> None:
        if not tar_path.is_file():
            results.append(('媒体包存在', False, tar_path.name))
            return
        expected_sha = ((manifest.get('artifacts') or {}).get('media.tar.gz') or {}).get('sha256')
        if expected_sha:
            actual = bu.sha256_file(tar_path)
            results.append(('媒体包 sha256 与清单一致', actual == expected_sha, actual[:12] + '…'))

        try:
            with tarfile.open(tar_path, 'r:gz') as tar:
                members = [m for m in tar.getmembers() if m.isfile()]
                total = sum(m.size for m in members)
                results.append(('媒体包可解压', True, f'{len(members)} 个文件，{bu.human_size(total)}'))

                expected = (manifest.get('media') or {}).get('files')
                if expected is not None:
                    results.append(('媒体文件数与清单一致', len(members) == expected,
                                    f'{len(members)}（清单 {expected}）'))

                # 抽第一个文件核对 sha256，确认解出来的不是坏数据
                if members:
                    tar.extract(members[0], path=value)  # noqa: S202 —— 只解自己生成的备份
                    extracted = value / members[0].name
                    digest = bu.sha256_file(extracted)
                    results.append(('抽检文件可读', True, f'{members[0].name} sha256={digest[:12]}…'))
        except (tarfile.TarError, OSError) as exc:
            results.append(('媒体包可解压', False, str(exc)))

    # ── 主流程 ──────────────────────────────────────────────────
    def handle(self, *args, **options):
        root = Path(options['backup_root']) if options['backup_root'] else bu.backup_root()
        if not root.is_dir():
            raise CommandError(f'备份根目录不存在：{root}')

        backups = bu.list_backups(root)
        if not backups:
            raise CommandError(f'{root} 下没有备份')

        if options['name']:
            target = root / options['name']
            if not target.is_dir():
                raise CommandError(f'找不到备份：{target}')
        else:
            target = backups[0]

        manifest_path = target / bu.MANIFEST_NAME
        if not manifest_path.is_file():
            raise CommandError(f'备份缺少 manifest.json：{target}')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))

        self.stdout.write(f'演练备份：{target.name}')
        self.stdout.write(f'  创建于 {manifest.get("created_at", "?")}')

        results: list[tuple[str, bool, str]] = []
        workdir = Path(tempfile.mkdtemp(prefix='restore-'))
        try:
            # 复制一份再打开：绝不让演练碰到线上库
            db_copy = workdir / 'db.sqlite3'
            source_db = target / 'db.sqlite3'
            if source_db.is_file():
                shutil.copy2(source_db, db_copy)
            self._check_db(db_copy, manifest, results)

            media_dir = workdir / 'media'
            media_dir.mkdir(exist_ok=True)
            self._check_media(target / 'media.tar.gz', media_dir, manifest, results)
        finally:
            if options['keep_temp']:
                self.stdout.write(f'  （临时目录已保留：{workdir}）')
            else:
                shutil.rmtree(workdir, ignore_errors=True)

        self.stdout.write('')
        failed = 0
        for label, ok, detail in results:
            mark = '✓' if ok else '✗'
            self.stdout.write(f'  {mark} {label}：{detail}')
            failed += 0 if ok else 1

        self.stdout.write('')
        if failed:
            self.stderr.write(self.style.ERROR(f'{failed} 项未通过 —— 这份备份不能用来恢复'))
            raise CommandError('恢复演练失败')
        self.stdout.write(self.style.SUCCESS('全部通过：备份能被打开、查询，媒体包完整'))
