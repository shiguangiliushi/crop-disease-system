"""词条改名（第 467 批）：**DB 与校准版 JSON 一起改**。

## 为什么不能只在后台改

`load_kb` 是**按中文名**匹配的（`_resolve()`），词条名是它和 DB 之间的连接键。
如果在「病害百科」里把名字改了、而校准版 JSON 没跟着改：

- 下次 `load_kb` 会报「未匹配到任何词条」；
- 谁看到这条报错都会以为是"数据坏了"，而不是"名字不同步"。

所以改名必须两边同时改。这个命令就是干这件事的，并且：

- **dry-run 默认**（不写库、不改文件）；
- **重名检查**：同作物下已有同名词条 → 拒绝（`PestInfo` 对 `(name, crop_type)` 有唯一约束，
  硬改会直接抛 IntegrityError）；
- **id 不变**：识别记录/纠错反馈引用的都是 id，改名不影响它们；
- **幂等**：DB 或 JSON 任何一边已经改过都能继续跑（例如"先更新语料、再改库"，
  或两条命令重复执行）。

## 用法

```bash
# 看看会改什么（不写库）
python manage.py rename_pests --map "葡萄叶枯病=葡萄大褐斑病" --json /app/kb.json

# 真正执行
python manage.py rename_pests --map "…" --json /app/kb.json --apply
```

`--json` 必须指向**校准版 JSON**。容器里默认路径不可用（见 `load_kb` 的说明），
通常先用 `docker compose cp` 把它拷进容器，再指向 `/app/kb.json`。
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...models import PestInfo

DEFAULT_NOTE = '2026-11-29 第 467 批：按专家核对结果规范命名（DB 与校准版同步）。'


def _parse_map(raw: str) -> list[tuple[str, str]]:
    pairs = []
    for chunk in (raw or '').split(','):
        chunk = chunk.strip()
        if not chunk:
            continue
        if '=' not in chunk:
            raise CommandError(f'--map 的每一项都要写成 旧名=新名：{chunk!r}')
        old, new = (part.strip() for part in chunk.split('=', 1))
        if not old or not new:
            raise CommandError(f'--map 里有空名字：{chunk!r}')
        pairs.append((old, new))
    if not pairs:
        raise CommandError('--map 不能为空')
    return pairs


class Command(BaseCommand):
    help = '词条改名（DB + 校准版 JSON 同步改；默认 dry-run）'

    def add_arguments(self, parser):
        parser.add_argument('--map', default='', help='旧名=新名，多个用逗号分隔')
        parser.add_argument('--json', default='', help='校准版 JSON 路径（容器内一般是 /app/kb.json）')
        parser.add_argument('--apply', action='store_true', help='真正写库/写文件（默认只预演）')
        parser.add_argument('--note', default=DEFAULT_NOTE, help='追加到 calibration_notes 的说明')

    def handle(self, *args, **options):
        pairs = _parse_map(options['map'])
        payload_path = Path(options['json'] or '')
        if not payload_path.is_file():
            raise CommandError(
                f'找不到校准版 JSON：{payload_path}\n'
                '容器里先：docker compose cp "docs/knowledge_base/作物病害知识库_校准版.json" '
                'backend:/app/kb.json，再 --json /app/kb.json'
            )

        payload = json.loads(payload_path.read_text(encoding='utf-8'))
        records = payload.get('records', [])
        by_name = {item.get('name'): item for item in records}

        plan = []
        problems = []
        for old, new in pairs:
            pest_old = PestInfo.objects.filter(name=old).first()
            pest_new = PestInfo.objects.filter(name=new).first()
            record_old = by_name.get(old)
            record_new = by_name.get(new)

            db_done = pest_old is None and pest_new is not None
            if pest_old is None and not db_done:
                problems.append(f'库里没有词条：{old}（也没有已改名的 {new}）')
            if pest_old is not None:
                clash = (PestInfo.objects
                         .filter(name=new, crop_type=pest_old.crop_type)
                         .exclude(pk=pest_old.pk).first())
                if clash is not None:
                    problems.append(
                        f'{new} 在同作物（{pest_old.crop_type}）下已存在（id={clash.pk}），拒绝改名'
                    )

            json_done = record_old is None and record_new is not None
            if record_old is None and not json_done:
                problems.append(f'校准版里没有记录：{old}（也没有已改名的 {new}）')
            plan.append((old, new, pest_old, record_old, db_done, json_done))

        if problems:
            for item in problems:
                self.stderr.write(self.style.ERROR(f'  ✗ {item}'))
            raise CommandError(f'有 {len(problems)} 个问题，未做任何修改')

        self.stdout.write(self.style.MIGRATE_HEADING('改名计划（dry-run 也会列出来）'))
        for old, new, pest, _record, db_done, json_done in plan:
            db_tag = '库已是新名' if db_done else f'#{pest.pk}'
            json_tag = '，语料已是新名' if json_done else ''
            self.stdout.write(f'  {db_tag:<10} {old}  →  {new}{json_tag}')

        if not options['apply']:
            self.stdout.write(self.style.WARNING('以上是 dry-run。确认无误后加 --apply。'))
            return

        note = (options['note'] or DEFAULT_NOTE).strip()
        changed_db = changed_json = 0
        with transaction.atomic():
            for old, new, pest, record, _db_done, _json_done in plan:
                if pest is not None:
                    pest.name = new
                    pest.save(update_fields=['name'])
                    changed_db += 1
                if record is not None:
                    previous = record.get('calibration_notes') or ''
                    record['name'] = new
                    record['calibration_notes'] = (previous + '\n' if previous else '') + note
                    changed_json += 1
                self.stdout.write(self.style.SUCCESS(f'  ✓ {old} → {new}'))

            if changed_json:
                payload_path.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8',
                )

        self.stdout.write(self.style.SUCCESS(
            f'已改名：库 {changed_db} 条 / 语料 {changed_json} 条（{payload_path.name}）。'
            '建议再跑一次 load_kb --dry-run 确认 0 未匹配。'
        ))
