"""`attach_pest_images` —— 给病害词条批量挂配图（第 602 批）

================================================================================
为什么单独做一个命令，而不是在 admin 里一张张传
================================================================================
病害百科里 27 条新词条没有配图（黄瓜四病、虫害六条、缺素/肥害/日灼等）。
这些图线下已经整理成"序号 ↔ 词条"的对照表，手动在 Django admin 里传 27 张：
  · 慢，且容易**传错行**（黄瓜霜霉病传成白粉病，肉眼很难发现）；
  · 图片文件名会被 storage 重命名成随机串，事后对不上号；
  · 没有幂等性，重跑一次就多一批孤儿文件。

本命令把这件事做成**可预演、可复跑**的：

    python manage.py attach_pest_images --dir <图片目录> --dry-run
    python manage.py attach_pest_images --dir <图片目录> --apply
    python manage.py attach_pest_images --make-template     # 生成待填对照表

## 文件名怎么对应到词条（按优先级）

1. **英文标识符全等**：`cucumber_downy_mildew.jpg`（运维整理后的命名，URL 友好）；
2. **词条名包含**：文件名里直接出现词条中文名（`40_黄瓜霜霉病.jpg`），取最长匹配；
3. **序号兜底**：只有数字的文件名才用（按名称排序的次序）；
4. 都匹配不上 → 进 `未匹配` 列表，**不猜**（宁可让人补，也不要挂错图）。

⚠️ 第 604 批修正：文件名里的数字**不能当主判据**。有人按"名称排序序号"命名、
有人按 `PestInfo.id` 命名，而语料扩过之后两者必然错位
（实测本地 id 40 = 黄瓜霜霉病，生产 id 45 才是同一条）。所以名称/标识符优先。

一个文件同时匹配到多条、或一条词条被多个文件匹配 → 都算**歧义**，同样不写。

## 落盘与命名

- 复制到 `MEDIA_ROOT/pest_images/<english_identifier>.<ext>`：
  用英文标识符命名，**稳定可读**，重跑不会产生第二份；
- 已存在同名文件时：默认跳过（`--overwrite` 才覆盖）；
- 数据库只更新 `PestInfo.image`，不碰其它字段。

## 幂等

某个词条已经指向本次要挂的那张图 → 计入"已一致"，不再写库；
第二遍跑应输出「新增 0 / 已一致 N」。
"""
from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.models import PestInfo

#: 认得的图片后缀
IMAGE_SUFFIXES = ('.jpg', '.jpeg', '.png', '.webp')
#: 落盘子目录（与 `PestInfo.image.upload_to` 一致）
UPLOAD_DIR = 'pest_images'
#: 对照表模板路径：**repo 根**下的 docs/knowledge_base/。
#: 命令通常从 backend/ 运行，所以不能写相对 cwd 的路径（会落到 backend/docs/…）。
TEMPLATE_PATH = (
    Path(__file__).resolve().parents[4] / 'docs' / 'knowledge_base' / '词条配图表.csv'
)


@dataclass
class Plan:
    """一条词条要挂的图。"""

    pest: PestInfo
    source: Path
    target_name: str = ''
    reason: str = ''
    status: str = 'pending'          # pending / identical / conflict

    def __post_init__(self):
        if not self.target_name:
            self.target_name = f'{self.pest.english_identifier}{self.source.suffix.lower()}'


@dataclass
class Resolution:
    plans: list[Plan] = field(default_factory=list)
    unmatched: list[tuple[str, str]] = field(default_factory=list)      # (文件名, 原因)
    ambiguous: list[tuple[str, str]] = field(default_factory=list)


def _pest_order() -> list[PestInfo]:
    """词条顺序（序号来源）：按中文名排序，与对照表一致且稳定。"""
    return list(PestInfo.objects.order_by('name'))


def _match_number(name: str, order: list[PestInfo]) -> tuple[PestInfo | None, str]:
    """文件名开头的数字 → 词条（**兜底**，只在名称没匹配上时用）。

    ⚠️ 第 604 批：数字的含义**不统一** —— 有人按"库里按名称排序的次序"命名，
    有人按 `PestInfo.id` 命名，而这两个编号在"新增词条"之后必然错位
    （实测：本地 id 40 是黄瓜霜霉病，生产 id 45 才是同一条）。
    所以数字**不能**当主判据，只能在没有名称可用时兜底，并在输出里标明"按序号"。
    """
    head = ''
    for ch in name:
        if ch.isdigit():
            head += ch
        else:
            break
    if not head:
        return None, ''
    index = int(head)
    if 1 <= index <= len(order):
        return order[index - 1], f'序号 {index}（按名称排序）'
    return None, ''


def _match_identifier(stem: str, all_pests: list[PestInfo]) -> PestInfo | None:
    """文件名（去后缀）**正好等于** `english_identifier` → 词条。

    运维时经常先把图片整理成英文标识符再上传（URL 里不用中文转义），
    这时文件名里没有中文名、也没有序号，只能靠标识符命中。
    """
    key = stem.strip().lower()
    for pest in all_pests:
        ident = (pest.english_identifier or '').lower()
        if ident and key == ident:
            return pest
    return None


def _match_name(name: str, all_pests: list[PestInfo]) -> list[PestInfo]:
    """文件名里包含词条中文名（取最长匹配，避免「霜霉病」抢走「黄瓜霜霉病」）。"""
    hits = [p for p in all_pests if p.name and p.name in name]
    if not hits:
        return []
    longest = max(len(p.name) for p in hits)
    return [p for p in hits if len(p.name) == longest]


def resolve(files: list[Path]) -> Resolution:
    """把一组图片文件解析成"哪张图挂哪条词条"（纯函数，便于单测）。

    两阶段：
      ① 每个文件先独立找候选 —— **先按词条名，再按序号兜底**；
      ② 只有**恰好一个文件**指向某条词条时才落计划 —— 两个文件都说自己是
         「黄瓜霜霉病」时不猜谁对，两个都进歧义列表，让人来定。

    为什么名称优先：文件名里的数字可能是"名称排序序号"也可能是"数据库 id"，
    两者在语料扩过之后必然错位（实测会挂错图）。中文名是**跨环境稳定**的。
    """
    order = _pest_order()
    all_pests = list(order)
    result = Resolution()

    matched: list[tuple[Path, PestInfo, str]] = []
    for path in files:
        by_ident = _match_identifier(path.stem, all_pests)
        if by_ident is not None:
            matched.append((path, by_ident, f'英文标识符 {by_ident.english_identifier}'))
            continue

        named = _match_name(path.stem, all_pests)
        if len(named) == 1:
            matched.append((path, named[0], f'词条名「{named[0].name}」'))
            continue
        if len(named) > 1:
            result.ambiguous.append(
                (path.name, '同时匹配多个词条：' + '／'.join(x.name for x in named)))
            continue

        pest, how = _match_number(path.stem, order)
        if pest is not None:
            matched.append((path, pest, how))
            continue
        result.unmatched.append((path.name, '词条名与序号都没匹配上'))

    # 一条词条只接受一个文件
    by_pest: dict[int, list[tuple[Path, str]]] = {}
    for path, pest, reason in matched:
        by_pest.setdefault(pest.pk, []).append((path, reason))

    pests = {p.pk: p for p in all_pests}
    for pest_pk, items in by_pest.items():
        if len(items) > 1:
            names = '、'.join(path.name for path, _ in items)
            result.ambiguous.append(
                (names, f'同一词条「{pests[pest_pk].name}」被 {len(items)} 个文件匹配，无法判断用哪张'))
            continue
        path, reason = items[0]
        result.plans.append(Plan(pest=pests[pest_pk], source=path, reason=reason))
    return result


class Command(BaseCommand):
    help = '按「序号前缀 / 词条名」批量给词条挂配图（默认 dry-run；--apply 才写库）'

    def add_arguments(self, parser):
        parser.add_argument('--dir', default='', help='图片目录（含 27 张配图）')
        parser.add_argument('--dry-run', action='store_true', help='只打印计划，不复制、不写库')
        parser.add_argument('--apply', action='store_true', help='真正复制文件并更新数据库')
        parser.add_argument('--overwrite', action='store_true', help='目标文件已存在时覆盖')
        parser.add_argument('--in-place', action='store_true',
                            help='图片已经在 MEDIA_ROOT/pest_images 下：只更新数据库，不复制文件')
        parser.add_argument('--detach', default='',
                            help='解除挂图（按 english_identifier 逗号分隔），用于撤下不合适/无权使用的图')
        parser.add_argument('--make-template', action='store_true',
                            help='生成/刷新「词条配图表.csv」模板（列出无图词条）')
        parser.add_argument('--template', default=str(TEMPLATE_PATH), help='模板输出路径')

    # ── 输出小工具 ──────────────────────────────────────────────────────
    def _ok(self, text):
        self.stdout.write(f'  ✓ {text}')

    def _warn(self, text):
        self.stdout.write(self.style.WARNING(f'  ⚠ {text}'))

    def _bad(self, text):
        self.stdout.write(self.style.ERROR(f'  ✗ {text}'))

    def handle(self, *args, **options):
        if options['dry_run'] == options['apply'] and not options['make_template'] and not options['detach']:
            raise CommandError('请显式选择：--dry-run（预演）或 --apply（写库），或 --make-template')
        if options['make_template']:
            return self._write_template(Path(options['template']))

        if options['detach']:
            return self._detach(options['detach'], apply=options['apply'])

        directory = Path(options['dir'] or '')
        if not directory.is_dir():
            raise CommandError(f'图片目录不存在：{directory.resolve()}')

        files = sorted(
            p for p in directory.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
        )
        if not files:
            raise CommandError(f'{directory} 里没有图片（认得 {", ".join(IMAGE_SUFFIXES)}）')

        self.stdout.write(f'图片目录 {directory}｜候选文件 {len(files)} 张')
        resolution = resolve(files)

        # 第 607 批：把"已经在别处挂载的旧图"从"未匹配"里摘出来。
        # 实测扫 media/pest_images 时会出现 38 条 `image_*.JPG` 的未匹配噪声 ——
        # 它们是**老词条正在用的图**，不是待挂的新图，混在"未匹配"里会让人误以为
        # 有 38 张图没对上号。现在单独计数，报告只列真正没匹配上的。
        referenced = {
            Path(p.image.name).name
            for p in PestInfo.objects.exclude(image='').only('image')
            if p.image
        }
        already_mounted = [name for name, _why in resolution.unmatched if name in referenced]
        resolution.unmatched = [x for x in resolution.unmatched if x[0] not in referenced]

        media_root = Path(settings.MEDIA_ROOT)

        pending = []
        for plan in resolution.plans:
            target = media_root / UPLOAD_DIR / plan.target_name
            current = (plan.pest.image.name or '') if plan.pest.image else ''
            if current == f'{UPLOAD_DIR}/{plan.target_name}' and target.exists():
                plan.status = 'identical'
                continue
            if not options['in_place'] and target.exists() and not options['overwrite']:
                plan.status = 'conflict'
                plan.reason += '（目标文件已存在，需 --overwrite）'
                continue
            pending.append(plan)

        self._print_plans(resolution, pending, already_mounted)

        if not options['apply']:
            self._warn('dry-run：未复制文件、未写库')
            return

        created, updated = 0, 0
        for plan in pending:
            target_dir = media_root / UPLOAD_DIR
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / plan.target_name
            if options['in_place']:
                if not plan.source.exists():
                    self._bad(f'源文件不存在，跳过：{plan.source}')
                    continue
                if plan.source.resolve() != target.resolve():
                    shutil.copy2(plan.source, target)
                    created += 1
            else:
                shutil.copy2(plan.source, target)
                created += 1

            plan.pest.image.name = f'{UPLOAD_DIR}/{plan.target_name}'
            plan.pest.save(update_fields=['image'])
            updated += 1

        self._ok(f'复制文件 {created} 张，更新词条 {updated} 条')
        self._ok('建议复跑一次 --dry-run：新增应为 0')

    def _detach(self, raw: str, *, apply: bool):
        """把指定词条的配图清空（文件保留，便于换图或恢复）。"""
        identifiers = [x.strip() for x in raw.split(',') if x.strip()]
        pests = list(PestInfo.objects.filter(english_identifier__in=identifiers))
        if not pests:
            raise CommandError(f'没有匹配的词条：{identifiers}')
        for pest in pests:
            old = pest.image.name if pest.image else ''
            if apply and old:
                pest.image = ''
                pest.save(update_fields=['image'])
            self.stdout.write(f'  - {pest.name:<22} 原图 {old or "（无）"}')
        if apply:
            self._ok(f'已解除 {len(pests)} 条配图（文件未删除）')
        else:
            self._warn('dry-run：未写库')

    # ── 各类输出 ────────────────────────────────────────────────────────
    def _print_plans(self, resolution: Resolution, pending: list[Plan],
                     already_mounted: list[str] | None = None):
        self.stdout.write('')
        for plan in resolution.plans:
            mark = {'pending': '+', 'identical': '=', 'conflict': '!'}[plan.status]
            self.stdout.write(
                f'  {mark} {plan.pest.name:<22} ← {plan.source.name:<28} [{plan.reason}]'
                if plan.status == 'pending'
                else f'  {mark} {plan.pest.name:<22} ← {plan.source.name:<28} {plan.reason}'
            )

        if resolution.unmatched:
            self.stdout.write('')
            self._bad(f'未匹配 {len(resolution.unmatched)} 个：')
            for name, why in resolution.unmatched:
                self.stdout.write(f'      · {name}：{why}')
        if resolution.ambiguous:
            self.stdout.write('')
            self._bad(f'有歧义 {len(resolution.ambiguous)} 个（不写，避免挂错图）：')
            for name, why in resolution.ambiguous:
                self.stdout.write(f'      · {name}：{why}')

        self.stdout.write('')
        same = sum(1 for p in resolution.plans if p.status == 'identical')
        conflict = sum(1 for p in resolution.plans if p.status == 'conflict')
        already_mounted = already_mounted or []
        if already_mounted:
            self.stdout.write(
                f'  （另有 {len(already_mounted)} 张是**已挂载的旧图**，不参与本次匹配）')
        self.stdout.write(
            f'计划：新增/更新 {len(pending)} 条｜已一致 {same} 条｜冲突 {conflict} 条'
            f'｜未匹配 {len(resolution.unmatched)} 个｜歧义 {len(resolution.ambiguous)} 个'
        )

    def _write_template(self, path: Path):
        """生成「序号 / 名称 / 作物 / 英文标识 / 现有图 / 待放文件名」CSV。"""
        order = _pest_order()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', encoding='utf-8-sig', newline='') as fh:
            writer = csv.writer(fh)
            writer.writerow(['序号', '名称', '作物', '英文标识', '现有配图', '待放文件名（对照表填这里）'])
            missing = 0
            for index, pest in enumerate(order, start=1):
                has = bool(pest.image)
                if not has:
                    missing += 1
                writer.writerow([
                    index, pest.name, pest.crop_type or '', pest.english_identifier or '',
                    '有' if has else '无', '',
                ])
        self._ok(f'模板已写入 {path}（共 {len(order)} 条，其中无图 {missing} 条）')
