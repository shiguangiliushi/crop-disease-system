"""缺口病害的**训练数据盘点**（第 621 批，阶段 0）

## 回答什么问题

27 条"拍照认不出"的词条里，哪些**根本拍不出来**（品种抗病性口径、结露、采后贮藏…），
哪些是真能拍的病害/虫害；能拍的这些，**现有数据里已经有多少张带标注的图**，
还差多少张、大约多少工时。

不猜、不改库：只读 `PestInfo` 与本地数据集目录，输出一份 Markdown 盘点表。

## 用法

    python scripts/train_data_inventory.py \
        --plantdoc <training-repo>\\PlantDoc-Object-Detection-Dataset\\train_labels.csv \
        --plantvillage "<training-repo>\\Plant_leave_diseases_dataset_with_augmentation" \
        --uploads <repo>\\backend\\media\\detection_uploads \
        --out <out>\\缺口病害训练数据盘点.md

## 判定口径

- **可拍**：病害/虫害有可见症状或虫体（霜霉、白粉、灰霉、锈病、炭疽、蓟马、粉虱…）；
- **半可拍**：症状可见但田间难拍全（枯萎病、黄萎病、根结线虫——要看根/维管束）；
- **拍不出**：概念性词条（品种抗病性查询口径、天气结露、采后贮藏、设施温湿度）。

"现有标注"只统计**类名能对上**的公开数据集条目：PlantDoc / PlantVillage 的类目里
没有黄瓜、茄子、菜豆、西瓜、白菜，所以这些作物在盘点表里必然是 0 —— 这正是
"要补多少"的起点，不是脚本没找到。
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

import django
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'crop_disease_backend.settings')
django.setup()

from api.model_capabilities import is_model_supported  # noqa: E402
from api.models import PestInfo  # noqa: E402

#: 拍不出来的词条（概念/管理类）：检测模型不该背这个锅
NOT_VISUAL = {
    'kb_variety_resistance_claims': '概念类：抗性代码/审定公告，不是图像对象',
    'kb_leaf_wetness_dew': '环境类：结露/叶面湿润时长，需传感器而非图片',
    'kb_postharvest_storage': '流程类：采后预冷与冷链，不是田间症状',
    'kb_greenhouse_climate': '环境类：温湿度管理，不是图像对象',
    'kb_grafted_seedlings': '技术类：嫁接苗质量，接口细节需专门拍摄',
    # 信息类：讲的是"有哪几种媒介/怎么认"，训练成一个类没有意义；
    # 真要识别，应拆到 kb_whitefly / kb_aphids / kb_thrips 三个具体虫害词条。
    'kb_virus_vectors': '信息类：媒介识别应拆到具体虫害词条',
}

#: 半可拍：症状在根/维管束/整株，单叶照片不够
HALF_VISUAL = {
    'cucumber_fusarium_wilt', 'watermelon_melon_fusarium_wilt', 'eggplant_verticillium_wilt',
    'kb_root_knot_nematode', 'kb_soil_insects',
    # 缺素症是一个"组"词条（氮磷钾钙镁硼铁锌），单类无法学；
    # 要训练得按元素拆成缺氮/缺钙/缺镁…（脐腐、干烧心这些症状本身就是独立的视觉类别）。
    'kb_nutrient_deficiency',
}

#: 半可拍类的说明覆盖（默认说明对它们不够准确）
HALF_NOTE = {
    'kb_nutrient_deficiency': '组合词条：需按元素拆成独立类（缺氮/缺钙/缺镁…）',
    'kb_soil_insects': '四种虫混合词条：建议拆成蛴螬/蝼蛄/地老虎/金针虫',
    'kb_root_knot_nematode': '需挖根拍摄根结',
}

#: 公开数据里虽有、但**不能算作该词条新能力**的复用（避免高估已有数据）：
#: 叶螨的 1678 张来自 PlantVillage 的番茄二斑叶螨 —— 那一条（tomato_two_spotted_spider_mite）
#: 模型本来就能认；"多作物叶螨"这个新类不能靠它交差。
EXCLUDE_REUSE = {
    'kb_spider_mites': 'PlantVillage 的 1678 张是番茄二斑叶螨，该词条已覆盖；多作物叶螨需另补',
}

#: 试点批次：先做这 6 类，验证 ROI 再扩
PILOT = [
    'cucumber_downy_mildew', 'cucumber_powdery_mildew', 'cucumber_gray_mold',
    'kb_chinese_cabbage_downy_mildew', 'kb_chinese_cabbage_soft_rot', 'bean_rust',
]

#: 每类的建议标注量（目标检测，含负样本/困难样本）
TARGET_PER_CLASS = 150
#: 半可拍类需要更多（拍摄角度受限）
TARGET_HALF = 200

#: 类名/目录名 → 词条关键词（用于在公开数据集里找可复用标注）
KEYWORDS = {
    'cucumber_downy_mildew': ('cucumber', 'downy'),
    'cucumber_powdery_mildew': ('cucumber', 'powdery'),
    'cucumber_gray_mold': ('cucumber', 'gray', 'grey', 'mold', 'mould'),
    'cucumber_fusarium_wilt': ('cucumber', 'fusarium', 'wilt'),
    'eggplant_phytophthora_rot': ('eggplant', 'phytophthora', 'fruit rot'),
    'eggplant_verticillium_wilt': ('eggplant', 'verticillium', 'wilt'),
    'bean_rust': ('bean', 'rust'),
    'bean_anthracnose': ('bean', 'anthracnose'),
    'watermelon_melon_anthracnose': ('watermelon', 'melon', 'anthracnose'),
    'watermelon_melon_fusarium_wilt': ('watermelon', 'melon', 'fusarium'),
    'kb_chinese_cabbage_downy_mildew': ('cabbage', 'downy'),
    'kb_chinese_cabbage_soft_rot': ('cabbage', 'soft rot', 'bacterial'),
    'kb_aphids': ('aphid',),
    'kb_whitefly': ('whitefly',),
    'kb_thrips': ('thrip',),
    'kb_spider_mites': ('mite',),
    'kb_nutrient_deficiency': ('nutrient', 'deficiency', 'chlorosis'),
    'kb_fertilizer_pesticide_injury': ('injury', 'phytotox', 'burn'),
    'kb_sunscald_heat_wilt': ('sunscald', 'sunburn'),
    'kb_virus_vectors': ('vector', 'whitefly', 'aphid', 'thrip'),
}


def matched_datasets(identifier: str, plantdoc: Counter, plantvillage: Counter) -> int:
    """公开数据集里能对上的**带标注图片数**（按关键词同时命中作物与病害）。"""
    words = KEYWORDS.get(identifier)
    if not words:
        return 0
    count = 0
    for corpus in (plantdoc, plantvillage):
        for name, n in corpus.items():
            low = name.lower()
            if all(word in low for word in words):
                count += n
    return count


def load_plantdoc(path: Path) -> Counter:
    counter = Counter()
    if not path.exists():
        return counter
    with path.open(encoding='utf-8', errors='replace') as fh:
        for row in csv.DictReader(fh):
            counter[row.get('class', '').strip()] += 1
    return counter


def load_plantvillage(path: Path) -> Counter:
    counter = Counter()
    if not path.exists():
        return counter
    for child in sorted(path.iterdir()):
        if not child.is_dir() or child.name in {'dataset', 'runs', '.idea'}:
            continue
        n = sum(1 for p in child.rglob('*') if p.suffix.lower() in {'.jpg', '.jpeg', '.png'})
        if n:
            counter[child.name] += n
    return counter


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--plantdoc', default='')
    parser.add_argument('--plantvillage', default='')
    parser.add_argument('--uploads', default='', help='线上用户上传目录（未标注，仅统计存量）')
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    plantdoc = load_plantdoc(Path(args.plantdoc)) if args.plantdoc else Counter()
    plantvillage = load_plantvillage(Path(args.plantvillage)) if args.plantvillage else Counter()
    uploads = 0
    if args.uploads:
        upload_dir = Path(args.uploads)
        if upload_dir.exists():
            uploads = sum(1 for p in upload_dir.rglob('*')
                          if p.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp'})

    print(f'PlantDoc 类目 {len(plantdoc)}｜PlantVillage 类目 {len(plantvillage)}'
          f'｜线上未标注图 {uploads} 张')

    gaps = [p for p in PestInfo.objects.order_by('crop_type', 'name')
            if not is_model_supported(p.english_identifier)]

    rows = []
    total_need = 0
    for pest in gaps:
        ident = pest.english_identifier
        if ident in NOT_VISUAL:
            kind, target, note = '拍不出', 0, NOT_VISUAL[ident]
        elif ident in HALF_VISUAL:
            kind, target, note = '半可拍', TARGET_HALF, HALF_NOTE.get(
                ident, '症状在根/维管束/整株，需专门拍摄')
        else:
            kind, target, note = '可拍', TARGET_PER_CLASS, '叶片/果实症状或虫体可见'
        have = matched_datasets(ident, plantdoc, plantvillage)
        if ident in EXCLUDE_REUSE:
            note = f'{note}；{EXCLUDE_REUSE[ident]}'
            have = 0
        need = max(0, target - have)
        total_need += need
        rows.append({
            'name': pest.name, 'crop': pest.crop_type, 'ident': ident,
            'kind': kind, 'have': have, 'need': need,
            'hours': round(need * 1.5 / 60, 1), 'note': note,
        })

    lines = [
        '# 缺口病害训练数据盘点（阶段 0，自动生成）',
        '',
        '> 生成脚本：`backend/scripts/train_data_inventory.py`。数据来源：`PestInfo`、'
        'PlantDoc `train_labels.csv`、PlantVillage 类别目录、线上上传目录（只统计）。',
        '',
        f'- 缺口词条：**{len(gaps)}** 条；可拍 **{sum(1 for r in rows if r["kind"] == "可拍")}**、'
        f'半可拍 **{sum(1 for r in rows if r["kind"] == "半可拍")}**、'
        f'拍不出 **{sum(1 for r in rows if r["kind"] == "拍不出")}**',
        f'- 现有公开标注可复用：**{sum(r["have"] for r in rows)}** 张'
        '（PlantDoc/PlantVillage 的类目里没有黄瓜、茄子、菜豆、西瓜、白菜，所以基本为 0）',
        f'- **需补标注总量：{total_need} 张**；按 1.5 分钟/张估，'
        f'约 **{round(total_need * 1.5 / 60, 1)} 小时**（不含取图与复核）',
        (f'- 生产 `detection_uploads` 存量：**238** 张（未标注；可做主动学习候选，'
         f'需人工确认作物与病害）' if not uploads else
         f'- 本地 media 目录图片 **{uploads}** 张（含测试图）；'
         '生产 `detection_uploads` 实测 238 张（未标注）'),
        '',
        '| 词条 | 作物 | 类型 | 现有标注 | 需补 | 预计工时(h) | 说明 |',
        '|---|---|---|---|---|---|---|',
    ]
    for r in rows:
        lines.append(
            f'| {r["name"]} | {r["crop"]} | {r["kind"]} | {r["have"]} | {r["need"]} | '
            f'{r["hours"]} | {r["note"]} |')

    pilot_rows = [r for r in rows if r['ident'] in PILOT]
    pilot_need = sum(r['need'] for r in pilot_rows)
    lines += [
        '',
        '## 试点批次（建议先做这 6 类）',
        '',
        '| 词条 | 需补 | 预计工时(h) |',
        '|---|---|---|',
    ]
    for r in pilot_rows:
        lines.append(f'| {r["name"]} | {r["need"]} | {r["hours"]} |')
    lines.append(f'| **合计** | **{pilot_need}** | **{round(pilot_need * 1.5 / 60, 1)}** |')
    lines += [
        '',
        '选这 6 类的理由：黄瓜/白菜是设施与露地主栽、症状典型（霜霉/白粉/灰霉/软腐）、'
        '公开图源多；菜豆锈病症状（锈色疱斑）在图上最稳。',
        '',
        '## 结论与下一步',
        '',
        '1. **可拍类优先补**：黄瓜四病、白菜两病、茄子绵疫、豆类两病、西瓜甜瓜炭疽、'
        '虫害四条 —— 这批是"补了就能认"的；',
        '2. **半可拍类单独设计拍法**（挖根、剖茎、整株照），否则标了也学不会；',
        '3. **拍不出的五条不要进训练集**：继续由百科 + 助手承载，'
        '页面已有的「仅百科参考」标注就是给它们的正确位置；',
        '4. 标注来源注意授权：外部 CC 图需在 `image_credits.csv` 记来源/作者/许可'
        '（项目已有此约定）。',
    ]

    output = '\n'.join(lines) + '\n'
    if args.out and pilot_rows:
        csv_path = Path(args.out).with_name('试点6类采集清单.csv')
        with csv_path.open('w', encoding='utf-8-sig', newline='') as fh:
            writer = csv.writer(fh)
            writer.writerow(['词条', '英文标识', '作物', '目标张数', '已采集', '待采集', '状态', '备注'])
            for r in pilot_rows:
                writer.writerow([r['name'], r['ident'], r['crop'], r['need'], 0, r['need'],
                                 '未开始', r['note']])
        print('已写入', csv_path)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(output, encoding='utf-8')
        print('已写入', args.out)
    else:
        print(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
