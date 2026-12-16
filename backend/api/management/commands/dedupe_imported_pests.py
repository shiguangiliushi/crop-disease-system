"""清理由错误导入产生的重复词条（第 463 批）。

## 背景（这是一个真实的教训）

第 453 批给阈值表加"中文类别名"时，**自己写了一套匹配规则**（去非字母数字 + 小写 +
试"整串 / `___` 后一段"两个键）。而库里 38 条词条的 `english_identifier` 与模型类名写法
本来就不同：

| 模型类名 | 库里标识符 |
|---|---|
| `Orange___Haunglongbing_(Citrus_greening)`（模型把 Huanglongbing 拼成 Haunglongbing） | `citrus_greening` |
| `Pepper,_bell___healthy` | `pepper_healthy` |
| `Squash___Powdery_mildew` | `pumpkin_powdery_mildew` |
| `Tomato___Spider_mites Two-spotted_spider_mite` | `tomato_two_spotted_spider_mite` |

于是这 8 类被误判成"词库缺失"（其实**一条都不缺**，每条都有 5 条防治措施），
进而生成了一份导入表 —— 用户在管理端批量导入了 6 条，**产生了重复词条**
（同一病害两条记录）。

本命令负责把重复的那 6 条清掉，并用 `pest_lookup.find_pest_info` 判断
"原来的那条是哪一条"，而不是再写一套匹配。

## 用法

```bash
# 1) 先看（默认 dry-run，不写库）
python manage.py dedupe_imported_pests

# 2) 确认无误后执行
python manage.py dedupe_imported_pests --apply
```

## 安全约定

- 只处理**这几个已知的模型类名**（硬编码白名单），不会误删别的词条；
- 如果重复词条被 `Feedback.corrected_pest` 引用过**跳过不删**（删了会把用户纠错指向空）；
- 删除前打印名字与 id，删除后打印剩余条数。
"""
from django.core.management.base import BaseCommand
from django.db.models import Count

from ...models import Feedback, PestInfo

#: 第 463 批导入表里那 6 行用过的模型类名（**只处理这些**）
IMPORTED_IDENTIFIERS = (
    'Corn___Cercospora_leaf_spot Gray_leaf_spot',
    'Grape___Esca_(Black_Measles)',
    'Grape___Leaf_blight_(Isariopsis_Leaf_Spot)',
    'Pepper,_bell___Bacterial_spot',
    'Squash___Powdery_mildew',
    'Tomato___Spider_mites Two-spotted_spider_mite',
)


class Command(BaseCommand):
    help = '清理第 463 批误导入的重复词条（默认 dry-run，--apply 才删）'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help='真正删除（默认只列出候选）')
        parser.add_argument(
            '--prefer-imported', action='store_true',
            help='反过来：保留新导入的词条（内容更全），删掉旧的同病词条', 
        )
        parser.add_argument('--json', action='store_true', help='输出 JSON')

    def handle(self, *args, **options):
        from ...pest_lookup import find_pest_info

        apply = options['apply']
        rows = []
        skipped = []

        for identifier in IMPORTED_IDENTIFIERS:
            duplicate = PestInfo.objects.filter(english_identifier=identifier).first()
            if duplicate is None:
                continue

            # 用项目自己的匹配规则找出"原本那条"（不是重复的这条）
            canonical, note = find_pest_info(
                identifier, exclude_ids=(duplicate.pk,),
            )
            if canonical is None or canonical.pk == duplicate.pk:
                skipped.append({'id': duplicate.pk, 'name': duplicate.name,
                                'reason': f'找不到可对应的原词条（{note}）'})
                continue

            #: 默认删"新导入的重复项"、保"原本那条"；
            #: `--prefer-imported` 反过来：保新（内容更全、剂量已补）、删旧。
            #: 两种模式下**都要**检查待删那条有没有被用户反馈引用。
            if options['prefer_imported']:
                target = canonical
            else:
                target = duplicate

            target_refs = Feedback.objects.filter(corrected_pest=target).count()
            if target_refs:
                skipped.append({
                    'id': target.pk, 'name': target.name,
                    'reason': f'待删词条被 {target_refs} 条用户反馈引用，跳过',
                })
                continue

            rows.append({
                'id': target.pk,
                'name': target.name,
                'identifier': target.english_identifier,
                'canonical_id': (duplicate if options['prefer_imported'] else canonical).pk,
                'canonical_name': (duplicate if options['prefer_imported'] else canonical).name,
                'canonical_identifier': (duplicate if options['prefer_imported'] else canonical).english_identifier,
                'prevention': target.prevention_methods.count(),
            })

        if options['json']:
            import json

            self.stdout.write(json.dumps({'candidates': rows, 'skipped': skipped},
                                         ensure_ascii=False, indent=2))
        else:
            self.stdout.write(self.style.MIGRATE_HEADING(
                f'重复词条候选 {len(rows)} 条；跳过 {len(skipped)} 条'))
            for row in rows:
                self.stdout.write(
                    f'  #{row["id"]:<4} {row["name"]}（{row["identifier"]}，防治 {row["prevention"]} 条）'
                    f'  ← 原本是 #{row["canonical_id"]} {row["canonical_name"]}'
                    f'（{row["canonical_identifier"]}）'
                )
            for item in skipped:
                self.stdout.write(self.style.WARNING(
                    f'  #{item["id"]} {item["name"]} —— {item["reason"]}'))

        if not rows:
            self.stdout.write(self.style.SUCCESS('没有需要清理的重复词条'))
            return
        if not apply:
            self.stdout.write(self.style.WARNING(
                '以上是 dry-run。确认无误后加 --apply 执行删除。'))
            return

        deleted = 0
        for row in rows:
            PestInfo.objects.filter(pk=row['id']).delete()   # 级联删除其防治措施
            deleted += 1
        remaining = PestInfo.objects.count()
        self.stdout.write(self.style.SUCCESS(
            f'已删除 {deleted} 条重复词条，剩余词条 {remaining} 条'))
