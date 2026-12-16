"""登记一版权重（第 528 批）

    # 登记但不激活（先看指纹对不对）
    python manage.py register_model_version --weights models/best.pt --name v1.3-yolov8n \
        --metrics '{"mAP50": 0.921, "P": 0.881, "R": 0.902}'

    # 登记并切为线上版本
    python manage.py register_model_version --weights models/best.pt \
        --name v1.3-yolov8n --metrics metrics.json --activate --notes "加入 200 张田间纠错样本"

    # 只改指标/备注（同名版本已存在时是更新，而不是报错）
    python manage.py register_model_version --name v1.3-yolov8n --metrics metrics.json

设计要点：

* **同名即更新**：权重重训后指标会变，不该因为"名字重复"就报错；
* **指纹自动算**：`--weights` 给了就算文件 sha256，`--classes-json` 或本地装了
  ultralytics 时算标签映射指纹；
* **类别错位拦截**：激活时若新版本的 `classes_sha256` 与"当前线上版本"不同，
  默认**拒绝**（这正是要防的事故），确需切换则加 `--force`。
"""

import hashlib
import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from api.models_model_version import ModelVersion


def _sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_of_classes(classes) -> str:
    payload = json.dumps(classes, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _load_classes_from_model(weights_path: str) -> dict:
    """用 ultralytics 读出模型的类别名（没装/加载失败就返回空，让调用方决定）。"""
    try:
        from ultralytics import YOLO
    except ImportError:
        return {}
    try:
        model = YOLO(weights_path)
        return {str(k): str(v) for k, v in dict(getattr(model, 'names', {}) or {}).items()}
    except Exception:  # noqa: BLE001 - 读不出类别不该阻塞登记
        return {}


class Command(BaseCommand):
    help = '登记/更新一个识别模型版本（可选设为当前线上版本）'

    def add_arguments(self, parser):
        parser.add_argument('--name', required=True, help='版本名，如 v1.3-yolov8n（唯一）')
        parser.add_argument('--weights', default='', help='权重文件路径（用于算 sha256 与类别）')
        parser.add_argument('--classes-json', default='', help='类别映射 JSON 文件（{id: 名称}）')
        parser.add_argument('--metrics', default='', help='指标 JSON：文件路径或内联 JSON')
        parser.add_argument('--trained-at', default='', help='训练完成时间（ISO 8601，如 2026-11-20T10:00:00+08:00）')
        parser.add_argument('--notes', default='', help='备注（训练数据来源/改动）')
        parser.add_argument('--activate', action='store_true', help='设为当前线上版本')
        parser.add_argument('--force', action='store_true',
                            help='标签映射与当前线上版本不同时仍然激活（危险，确认你知道在做什么）')

    # ── 小工具 ────────────────────────────────────────────────────────────
    def _parse_json_arg(self, raw: str, label: str):
        if not raw:
            return None
        text = raw
        if os.path.exists(raw):
            try:
                text = open(raw, encoding='utf-8').read()
            except OSError as exc:
                raise CommandError(f'读不了 {label} 文件：{exc}') from exc
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise CommandError(f'{label} 不是合法 JSON：{exc}') from exc

    # ── 主流程 ────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        name = options['name'].strip()
        if not name:
            raise CommandError('--name 不能为空')

        weights_path = options['weights'].strip()
        if weights_path and not os.path.exists(weights_path):
            raise CommandError(f'权重文件不存在：{weights_path}')

        metrics = self._parse_json_arg(options['metrics'], '--metrics') or {}
        classes = self._parse_json_arg(options['classes_json'], '--classes-json')

        # 类别：优先显式文件，其次从权重里读
        if classes is None:
            classes = _load_classes_from_model(weights_path) if weights_path else {}
        classes = {str(k): str(v) for k, v in (classes or {}).items()}

        weights_sha = _sha256_of_file(weights_path) if weights_path else ''
        classes_sha = _sha256_of_classes(classes) if classes else ''

        trained_at = None
        if options['trained_at']:
            from django.utils.dateparse import parse_datetime

            trained_at = parse_datetime(options['trained_at'])
            if trained_at is None:
                raise CommandError('--trained-at 需要 ISO 8601，例如 2026-11-20T10:00:00+08:00')

        current_active = ModelVersion.active()

        # ── 激活前的类别错位检查 ─────────────────────────────────────────
        if options['activate'] and classes_sha and current_active and current_active.classes_sha256:
            if classes_sha != current_active.classes_sha256 and not options['force']:
                raise CommandError(
                    '标签映射与当前线上版本不同，已拒绝激活：\n'
                    f'  当前线上：{current_active.name}（classes_sha256={current_active.classes_sha256[:12]}…）\n'
                    f'  本次登记：{name}（classes_sha256={classes_sha[:12]}…）\n'
                    '如果这是**有意**的（比如新增了病害类别），请确认：\n'
                    '  1. 前端/Django 里的病害词条也同步更新了；\n'
                    '  2. 历史记录不会被误解读；\n'
                    '然后加 --force 重跑。'
                )

        # ── 写入（同名即更新）────────────────────────────────────────────
        version, created = ModelVersion.objects.get_or_create(name=name)
        if weights_sha:
            version.weights_sha256 = weights_sha
        if classes:
            version.classes = classes
            version.classes_sha256 = classes_sha
        if metrics:
            version.metrics = {**(version.metrics or {}), **metrics}
        if trained_at is not None:
            version.trained_at = trained_at
        if options['notes']:
            version.notes = options['notes']
        if options['activate']:
            version.is_active = True
        elif created:
            version.is_active = False
        version.save()

        action = '已登记' if created else '已更新'
        self.stdout.write(self.style.SUCCESS(
            f'{action}模型版本 {version.name}'
            + ('（并设为线上版本）' if options['activate'] else '')
        ))
        self.stdout.write(f'  权重 sha256：{weights_sha[:16] + "…" if weights_sha else "（未提供权重）"}')
        self.stdout.write(f'  类别指纹：{classes_sha[:16] + "…" if classes_sha else "（未提供类别）"}'
                          f'（{len(classes)} 类）')
        if metrics:
            pretty = ', '.join(f'{k}={v}' for k, v in metrics.items())
            self.stdout.write(f'  指标：{pretty}')
        if version.is_active:
            self.stdout.write('  当前线上版本：' + version.name)
        elif current_active:
            self.stdout.write('  当前线上版本：' + current_active.name + '（本次未改动）')

        # 提示没有指标的常见疏忽
        if not metrics:
            self.stdout.write(self.style.WARNING(
                '  ⚠️ 没有指标 —— 建议至少记 mAP50 / P / R，否则事后无法比较两版好坏'
            ))
        if trained_at is None and not version.trained_at:
            self.stdout.write(self.style.WARNING(
                '  ⚠️ 没有训练时间（--trained-at）—— 时间线会查不出来'
            ))
