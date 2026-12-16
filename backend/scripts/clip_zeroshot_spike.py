"""CLIP 零样本分类的小规模离线评测（第 620 批）

## 和 openvocab_spike.py 的区别

系统已有**叶片检测**（`leaf_model`）负责把叶片框出来，所以"认病"这一步本质是
**对叶片区域做分类**，不一定非要开放词汇**检测**：
CLIP 零样本分类就能用一段文字定义一个新类别，而且模型只有 ~600MB、
CPU 单张几十毫秒级 —— 比 OWLv2 / Grounding DINO 轻一个数量级。

本脚本用**百科 27 张配图**（文件名 = `english_identifier`）量一次：
把 65 条词条的英文名当文本提示，看 CLIP 的 top-1 / top-3 命中率。

    python scripts/clip_zeroshot_spike.py --dir <images-dir> --only-new

注意：这是**分类**评测（整张图当叶片），线上要配合已有的叶片裁剪再跑。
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

#: 每条词条两种提示写法（取平均），单一句式对细粒度病害不够稳
TEMPLATES = (
    'a close-up photo of {name} on a {crop} leaf',
    'a photo of {name} disease symptoms on {crop} leaves',
)


def build_texts(new_only: bool, only: list[str]):
    rows = list(PestInfo.objects.order_by('english_identifier'))
    if new_only:
        rows = [r for r in rows if not is_model_supported(r.english_identifier)]
    if only:
        wanted = set(only)
        rows = [r for r in rows if r.english_identifier in wanted]

    texts, owners = [], []
    for row in rows:
        crop = (row.crop_type_en or row.crop_type or 'vegetable').strip()
        name = (row.name_en or row.name or '').strip()
        for template in TEMPLATES:
            texts.append(template.format(name=name, crop=crop))
            owners.append(row.english_identifier)
    return texts, owners


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--dir', required=True, help='图片目录，文件名=<english_identifier>.jpg')
    parser.add_argument('--model', default='openai/clip-vit-base-patch32')
    parser.add_argument('--only', default='')
    parser.add_argument('--only-new', action='store_true')
    parser.add_argument('--batch-size', type=int, default=8)
    args = parser.parse_args()

    os.environ.setdefault('HF_ENDPOINT', 'https://hf-mirror.com')

    import torch
    from transformers import CLIPModel, CLIPProcessor

    texts, owners = build_texts(args.only_new, [x for x in args.only.split(',') if x])
    classes = sorted(set(owners))
    print(f'词条 {len(classes)} 条｜文本提示 {len(texts)} 条｜模型 {args.model}')

    directory = Path(args.dir)
    images = [p for p in sorted(directory.iterdir())
              if p.suffix.lower() in IMAGE_SUFFIXES and p.stem in set(classes)]
    print(f'评测图片 {len(images)} 张（{directory}）')
    if not images:
        print('没有可评测的图片：文件名需为 <english_identifier>.jpg')
        return 2

    t0 = time.time()
    model = CLIPModel.from_pretrained(args.model).eval()
    processor = CLIPProcessor.from_pretrained(args.model)
    print(f'模型加载 {time.time() - t0:.1f}s')

    from PIL import Image

    with torch.no_grad():
        text_inputs = processor(text=texts, return_tensors='pt', padding=True)
        text_features = model.get_text_features(**text_inputs)
        text_features = text_features / text_features.norm(dim=-1, keepdim=True)

    # 每个词条聚合它自己的几条提示（取平均后归一化）
    class_vectors = {}
    for index, owner in enumerate(owners):
        vec = text_features[index]
        class_vectors.setdefault(owner, []).append(vec)
    class_vectors = {
        owner: torch.stack(vecs).mean(dim=0) / torch.stack(vecs).mean(dim=0).norm()
        for owner, vecs in class_vectors.items()
    }
    ordered = sorted(class_vectors)
    matrix = torch.stack([class_vectors[o] for o in ordered])

    top1 = top3 = 0
    latencies = []
    misses = []
    for path in images:
        expect = path.stem
        t = time.time()
        image = Image.open(path).convert('RGB')
        with torch.no_grad():
            inputs = processor(images=image, return_tensors='pt')
            feats = model.get_image_features(**inputs)
            feats = feats / feats.norm(dim=-1, keepdim=True)
            logits = (feats @ matrix.T).squeeze(0)
            probs = logits.softmax(dim=-1)
        latencies.append(time.time() - t)

        ranking = sorted(zip(ordered, probs.tolist()), key=lambda kv: kv[1], reverse=True)
        hit1 = ranking[0][0] == expect
        hit3 = expect in [name for name, _ in ranking[:3]]
        top1 += hit1
        top3 += hit3
        if not hit1:
            misses.append((expect, [f'{n}:{p:.2f}' for n, p in ranking[:3]]))

    n = len(images)
    print(f'\n结果：top1 {top1}/{n}（{top1 / n:.0%}）'
          f'｜top3 {top3}/{n}（{top3 / n:.0%}）'
          f'｜平均 {statistics.mean(latencies) * 1000:.0f} ms/张（CPU）')
    if misses:
        print('\n未命中 top-1 的样本：')
        for expect, ranked in misses:
            print(f'  · 期望 {expect:<32} 实际 {ranked}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
