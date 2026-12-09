"""`import_kb_new_entries` —— 为校准版知识库补建的**新词条**建行（只新增，不覆盖）。

## 为什么需要这个命令

`load_kb` 按中文名 `_resolve()` 到已有 `PestInfo`，查不到就报「未匹配到任何词条」，
**它只能更新、不能新建**（第 462 批已把这条写进文档，并纠正了"load_kb 能新建"的错误指引）。
所以 P2-01~P2-27 批次新增的黄瓜、茄子、白菜、豆类、虫害、缺素、药害、日灼、嫁接、
设施、采后、病毒媒介、品种抗病、结露等词条，必须先用本命令把**空行**建出来，
再用 `load_kb` 填内容。

本命令只做一件事：读校准版 JSON，对 `name` 尚未入库、且带有 `english_identifier` 的记录
`create` 一条 `PestInfo`（宁可留空症状/规律，也不覆盖任何已有数据）。

    python manage.py import_kb_new_entries --dry-run
    python manage.py import_kb_new_entries --apply

幂等：第二遍运行应输出"新增 0 条"。
"""
from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import PestInfo

DEFAULT_JSON = Path('..') / 'docs' / 'knowledge_base' / '作物病害知识库_校准版.json'


class Command(BaseCommand):
    help = '为校准版知识库新增词条建 PestInfo 空行（只新增；随后用 load_kb 填内容）'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只报告将新建哪些词条')
        parser.add_argument('--apply', action='store_true', help='真正写入')
        parser.add_argument('--json', default=str(DEFAULT_JSON), help='校准版 JSON 路径')

    def handle(self, *args, **options):
        if options['dry_run'] == options['apply']:
            raise CommandError('请显式选择模式：--dry-run 或 --apply（二选一）')

        path = Path(options['json'])
        if not path.exists():
            raise CommandError(f'找不到校准版 JSON：{path.resolve()}')
        payload = json.loads(path.read_text(encoding='utf-8'))
        records = payload.get('records', [])

        plan, skipped_existing, skipped_noid, conflicts = [], 0, 0, []
        existing_ids = set(PestInfo.objects.values_list('english_identifier', flat=True))
        existing_names = set(PestInfo.objects.values_list('name', flat=True))

        for rec in records:
            name = rec.get('name')
            ident = (rec.get('english_identifier') or '').strip()
            crop = (rec.get('crop_type') or '').strip()
            if name in existing_names:
                skipped_existing += 1
                continue
            if not ident or not crop:
                skipped_noid += 1
                self.stdout.write(self.style.WARNING(f'  ⚠ 跳过（缺 crop_type/english_identifier）：{name}'))
                continue
            if ident in existing_ids:
                conflicts.append((name, ident))
                continue
            plan.append((name, crop, ident))

        self.stdout.write(f'校准版记录 {len(records)} 条｜已在库 {skipped_existing} 条｜待新建 {len(plan)} 条')
        for name, crop, ident in plan:
            self.stdout.write(f'   + {crop} - {name}   [{ident}]')
        if conflicts:
            raise CommandError(f'英文标识符冲突：{conflicts}')

        if not options['apply']:
            self.stdout.write(self.style.WARNING('（dry-run，未写入）'))
            return

        created = 0
        with transaction.atomic():
            for name, crop, ident in plan:
                PestInfo.objects.create(
                    name=name,
                    crop_type=crop,
                    english_identifier=ident,
                    symptoms='暂无症状描述',
                    description='暂无详细描述',
                )
                created += 1
        self.stdout.write(self.style.SUCCESS(f'新建 {created} 条词条；下一步跑 load_kb 填内容'))
