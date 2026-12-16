"""把新增词条的英文译稿写进库（第 613 批）

## 为什么单独一个命令，而不是改 `apply_kb_en.py`

`docs/knowledge_base/apply_kb_en.py` 是第 197 批的**一次性工具**：里面写死了
`26 条病害 / 130 条防治 / 12 个档案` 的完整性预期，还 `sys.path.insert` 了
Windows 绝对路径 —— 语料扩到 65 条后它会直接判"不完整"，也没法在服务器上跑。

本命令只做一件事：**按 `english_identifier` 把译稿里的字段写进对应词条**，
适用于"陆续新增词条、陆续补英文"的节奏。

## 译稿结构

```jsonc
{
  "entries":  [ { "identifier": "...", "name_en": "...", "symptoms_en": "...", ... } ],
  "methods":  [ { "pest_identifier": "...", "category": "CHEMICAL", "measure_en": "..." } ]
}
```

`entries` 写词条字段（`name_en`/`crop_type_en`/`symptoms_en`/`description_en`），
`methods` 写**防治措施**的英文（按"词条 + 类别"定位，第 616 批新增）。

## 字段口径（重要）

- 只写**非空**字段：译稿里留空 = 本批未译，**不会**把中文抄进英文字段；
- 校验一：英文值里出现中日韩字符直接拒绝（那是没译干净）；
- 校验二：**中文里的每个数字都必须在英文里出现**（防治的稀释倍数、安全间隔期、
  施药间隔尤其要紧 —— 漏一个就是让英文用户按错的量打药）；
- 幂等：值没变就不写库，第二遍跑输出"更新 0 条"。

    python manage.py apply_kb_en_additions --dry-run
    python manage.py apply_kb_en_additions --apply
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from api.models import PestInfo, PreventionMethod

#: 默认译稿路径：repo 根/docs/knowledge_base/（命令从 backend/ 运行时 cwd 不同，按文件定位）
DEFAULT_JSON = (
    Path(__file__).resolve().parents[4] / 'docs' / 'knowledge_base' / '英文译稿_新增27条.json'
)

#: 允许写入的字段（其它字段即使译稿里有也不写，避免误改知识内容）
WRITABLE = ('name_en', 'crop_type_en', 'symptoms_en', 'description_en')

#: 中日韩字符（含全角标点）
CJK = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]')

#: 数字（含小数）：`5～30` `1.5%` `1/8` 都算
_NUMBER = re.compile(r'\d+(?:\.\d+)?')


def numbers_in(text: str) -> set[str]:
    """抽出文本里的数字（全角转半角、去掉前后空白）。

    为什么只比数字：换算倍数、安全间隔期、温湿度阈值是**用错就出事**的部分，
    译稿漏掉一个 `30 ℃` 或把 `1/8 英寸` 译丢，英文用户就会按错的量操作。
    量词与单位允许改写（`5～30 ℃` → `5-30 °C`），数字本身必须一一对应。
    """
    normalized = str(text or '').translate(str.maketrans('０１２３４５６７８９．', '0123456789.'))
    return set(_NUMBER.findall(normalized))


def _missing_numbers(pest: PestInfo, field_name: str, value: str) -> set[str]:
    """中文原文里的数字，英文里缺了哪些。

    只对 `symptoms_en` / `description_en` 生效：中文对应字段是 `symptoms` / `description`。
    中文原文为空时不校验（没有对照基准）。
    """
    zh_field = {'symptoms_en': 'symptoms', 'description_en': 'description'}.get(field_name)
    if not zh_field:
        return set()
    zh = getattr(pest, zh_field, '') or ''
    return numbers_in(zh) - numbers_in(value)


def _missing_numbers_in_measure(measure, value: str) -> set[str]:
    """防治措施的英文漏了中文里的哪些数字（稀释倍数、安全间隔期、施药间隔）。"""
    return numbers_in(measure.measure or '') - numbers_in(value)


class Command(BaseCommand):
    help = '把英文译稿（按 english_identifier 匹配）写入词条的 *_en 字段（默认 dry-run）'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只比对，不写库')
        parser.add_argument('--apply', action='store_true', help='真正写库')
        parser.add_argument('--json', default=str(DEFAULT_JSON), help='译稿 JSON 路径')

    def handle(self, *args, **options):
        if options['dry_run'] == options['apply']:
            raise CommandError('请显式选择：--dry-run 或 --apply（二选一）')

        path = Path(options['json'])
        if not path.exists():
            raise CommandError(f'找不到译稿：{path.resolve()}')
        payload = json.loads(path.read_text(encoding='utf-8'))
        entries = payload.get('entries') or []
        method_entries = payload.get('methods') or []
        if not entries and not method_entries:
            raise CommandError('译稿里既没有 entries 也没有 methods')

        rows = {row.english_identifier: row for row in PestInfo.objects.all()}
        unmatched, skipped_cjk, skipped_digits, updates = [], [], [], []
        method_unmatched, method_skipped_cjk, method_skipped_digits, method_updates = [], [], [], []

        for entry in entries:
            identifier = (entry.get('identifier') or '').strip()
            pest = rows.get(identifier)
            if pest is None:
                unmatched.append(identifier or f'（缺 identifier）{entry.get("name", "")}')
                continue

            changed = {}
            for field_name in WRITABLE:
                value = (entry.get(field_name) or '').strip()
                if not value:
                    continue            # 本批未译：保持库内原值，不拿中文凑数
                if CJK.search(value):
                    skipped_cjk.append((pest.name, field_name))
                    continue
                missing_numbers = _missing_numbers(pest, field_name, value)
                if missing_numbers:
                    skipped_digits.append((pest.name, field_name, sorted(missing_numbers)))
                    continue
                if getattr(pest, field_name) != value:
                    changed[field_name] = value

            if changed:
                updates.append((pest, changed))

        # ── 防治措施（第 616 批）──────────────────────────────────────
        for item in method_entries:
            pest_ident = (item.get('pest_identifier') or '').strip()
            category = (item.get('category') or '').strip().upper()
            value = (item.get('measure_en') or '').strip()
            if not value:
                continue                # 本批未译
            pest = rows.get(pest_ident)
            if pest is None:
                method_unmatched.append(f'{pest_ident or "（缺 pest_identifier）"} / {category}')
                continue
            # 同一词条同一类别可能有多条（如健康番茄有两条 AGRICULTURAL），
            # 用 `index`（0 起，按 id 排序）区分；不写 index 视为 0，保持旧行为。
            try:
                order_index = int(item.get('index') or 0)
            except (TypeError, ValueError):
                method_unmatched.append(f'{pest_ident} / {category}（index 不是整数）')
                continue
            same_category = list(
                PreventionMethod.objects.filter(pest=pest, category=category).order_by('id'))
            measure = same_category[order_index] if 0 <= order_index < len(same_category) else None
            if measure is None:
                method_unmatched.append(f'{pest_ident} / {category}（库中无该类防治）')
                continue
            if CJK.search(value):
                method_skipped_cjk.append((pest.name, category))
                continue
            missing = _missing_numbers_in_measure(measure, value)
            if missing:
                method_skipped_digits.append((pest.name, category, sorted(missing)))
                continue
            if (measure.measure_en or '') != value:
                method_updates.append((measure, value))

        self.stdout.write(
            f'译稿：词条字段 {len(entries)} 条｜防治措施 {len(method_entries)} 条'
            f'｜库内词条 {len(rows)} 条')
        for pest, changed in updates:
            fields = '、'.join(f'{k} ← {v[:42]}' for k, v in changed.items())
            self.stdout.write(f'  + {pest.name:<24} {fields}')
        if skipped_cjk:
            self.stdout.write(self.style.ERROR(
                f'  ✗ {len(skipped_cjk)} 个字段含中日韩字符（没译干净），已跳过：'))
            for name, field_name in skipped_cjk:
                self.stdout.write(f'      · {name} / {field_name}')
        if skipped_digits:
            self.stdout.write(self.style.ERROR(
                f'  ✗ {len(skipped_digits)} 个字段数字对不上（中文有、英文没有），已跳过：'))
            for name, field_name, missing in skipped_digits:
                self.stdout.write(f'      · {name} / {field_name} 缺 {", ".join(missing)}')
        if unmatched:
            self.stdout.write(self.style.WARNING(
                f'  ⚠ {len(unmatched)} 条译稿对不上库内词条（identifier 写错？）：'))
            for item in unmatched:
                self.stdout.write(f'      · {item}')

        for measure, value in method_updates:
            self.stdout.write(f'  + {measure.pest.name:<22} [{measure.category}] ← {value[:46]}')
        if method_skipped_cjk:
            self.stdout.write(self.style.ERROR(
                f'  ✗ {len(method_skipped_cjk)} 条防治英文含中日韩字符，已跳过'))
        if method_skipped_digits:
            self.stdout.write(self.style.ERROR(
                f'  ✗ {len(method_skipped_digits)} 条防治数字对不上，已跳过：'))
            for name, category, missing in method_skipped_digits:
                self.stdout.write(f'      · {name} / {category} 缺 {", ".join(missing)}')
        if method_unmatched:
            self.stdout.write(self.style.WARNING(
                f'  ⚠ {len(method_unmatched)} 条防治对不上库内记录：'))
            for item in method_unmatched:
                self.stdout.write(f'      · {item}')

        self.stdout.write(
            f'\n将更新 {len(updates)} 条词条｜未匹配 {len(unmatched)} 条'
            f'｜中文残留 {len(skipped_cjk)} 处｜数字不符 {len(skipped_digits)} 处'
            f'\n将更新 {len(method_updates)} 条防治｜防治未匹配 {len(method_unmatched)} 条'
            f'｜防治中文残留 {len(method_skipped_cjk)} 处｜防治数字不符 {len(method_skipped_digits)} 处')

        if not options['apply']:
            self.stdout.write(self.style.WARNING('（dry-run，未写入）'))
            return

        written = 0
        for pest, changed in updates:
            for field_name, value in changed.items():
                setattr(pest, field_name, value)
            pest.save(update_fields=list(changed))
            written += 1
        measures_written = 0
        for measure, value in method_updates:
            measure.measure_en = value
            measure.save(update_fields=['measure_en'])
            measures_written += 1
        self.stdout.write(self.style.SUCCESS(
            f'已更新 {written} 条词条、{measures_written} 条防治措施'))
        if (skipped_cjk or skipped_digits or unmatched
                or method_skipped_cjk or method_skipped_digits or method_unmatched):
            raise CommandError('存在未处理的条目，见上方输出（已写入的部分保留）')
