"""开放词汇检测的小规模离线评测（第 620 批）

## 这个脚本回答什么

系统现在用的是 **39 类闭集 YOLOv8**（`api/newmodels/best.pt`），
而知识库有 65 条词条 —— 有 27 条"拍照认不出"。
开放词汇模型（YOLO-World）可以用**文本提示**临时定义类别，
理论上能把那 27 条也纳入识别范围。

但"理论上"不够，得先量出来：

  · 用百科的 27 张配图（文件名就是 `english_identifier`）当评测集；
  · 让 YOLO-World 以 65 条词条的英文名作为类别提示；
  · 看 top-1 / top-3 命中率与 CPU 单张耗时。

## 用法（在 backend 目录下）

    # 只看 27 条新词条
    python scripts/openvocab_spike.py --dir ../docs/knowledge_base/词条配图_upload \
        --only-new --conf 0.15

    # 全部 65 条（文件按 <english_identifier>.jpg 命名）
    python scripts/openvocab_spike.py --dir ../docs/knowledge_base/词条配图_upload

    # 服务器上（容器内）
    python scripts/openvocab_spike.py --dir /app/media/pest_images --only-new

产物：逐图结果表 + top1/top3 命中率 + 平均耗时。**不改数据库、不碰线上模型。**
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

import django

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'crop_disease_backend.settings')
django.setup()

from api.model_capabilities import is_model_supported  # noqa: E402
from api.models import PestInfo  # noqa: E402

IMAGE_SUFFIXES = ('.jpg', '.jpeg', '.png', '.webp')


def build_prompts(new_only: bool, only: list[str] | None):
    """词条 → 文本提示。提示写法直接决定召回率，见方案文档「提示词设计」。"""
    rows = list(PestInfo.objects.order_by('english_identifier'))
    if new_only:
        rows = [r for r in rows if not is_model_supported(r.english_identifier)]
    if only:
        wanted = set(only)
        rows = [r for r in rows if r.english_identifier in wanted]

    prompts, by_prompt = [], {}
    for row in rows:
        crop = (row.crop_type_en or row.crop_type or '').strip()
        name_en = (row.name_en or row.name or '').strip()
        # 一个词条两种写法：不带作物、带作物；后者更准，前者兜底
        candidates = [f'{name_en} leaf lesion', f'{name_en} on {crop} leaf']
        for text in candidates:
            if text not in by_prompt:
                prompts.append(text)
                by_prompt[text] = row.english_identifier
    return prompts, by_prompt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--weights', default='yolov8s-worldv2.pt',
                        help='YOLO-World 权重（首次会自动下载；离线环境请给本地路径）')
    parser.add_argument('--dir', required=True, help='图片目录，文件名=<english_identifier>.jpg')
    parser.add_argument('--only', default='', help='只测这些 identifier（逗号分隔）')
    parser.add_argument('--only-new', action='store_true', help='只测模型原本认不出的词条')
    parser.add_argument('--conf', type=float, default=0.15, help='检测置信度阈值')
    parser.add_argument('--imgsz', type=int, default=640)
    args = parser.parse_args()

    from ultralytics import YOLOWorld

    prompts, by_prompt = build_prompts(args.only_new, [x for x in args.only.split(',') if x])
    print(f'提示词 {len(prompts)} 条｜对应词条 {len(set(by_prompt.values()))} 条')

    directory = Path(args.dir)
    images = [p for p in sorted(directory.iterdir())
              if p.suffix.lower() in IMAGE_SUFFIXES and p.stem in set(by_prompt.values())]
    print(f'评测图片 {len(images)} 张（{directory}）')
    if not images:
        print('没有可评测的图片：文件名需为 <english_identifier>.jpg')
        return 2

    started = time.time()
    model = YOLOWorld(args.weights)
    print(f'权重加载 {time.time() - started:.1f}s｜类别数 {len(prompts)}')
    model.set_classes(prompts)

    top1 = top3 = 0
    latencies = []
    misses = []
    for path in images:
        expect = path.stem
        t0 = time.time()
        result = model.predict(str(path), conf=args.conf, imgsz=args.imgsz, verbose=False)[0]
        latencies.append(time.time() - t0)

        scores: dict[str, float] = {}
        names = result.names or {}
        for box in result.boxes:
            label = names.get(int(box.cls.item()), '')
            identifier = by_prompt.get(label)
            if not identifier:
                continue
            score = float(box.conf.item())
            scores[identifier] = max(scores.get(identifier, 0.0), score)

        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        hit1 = bool(ranked) and ranked[0][0] == expect
        hit3 = expect in [identifier for identifier, _ in ranked[:3]]
        top1 += hit1
        top3 += hit3
        if not hit1:
            misses.append((expect, [f'{i}:{s:.2f}' for i, s in ranked[:3]]))

    n = len(images)
    print(f'\n结果：top1 {top1}/{n}（{top1 / n:.0%}）'
          f'｜top3 {top3}/{n}（{top3 / n:.0%}）'
          f'｜平均 {statistics.mean(latencies):.2f}s/张（{args.imgsz}px, CPU）')
    if misses:
        print('\n未命中 top-1 的样本：')
        for expect, ranked in misses:
            print(f'  · 期望 {expect:<32} 实际 {ranked}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
