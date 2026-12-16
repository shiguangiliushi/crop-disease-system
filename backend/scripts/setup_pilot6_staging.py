"""生成 45 类数据集配置与试点 6 类标注目录骨架（第 622 批，训练仓）

只做两件事，都不碰已有数据：
1. 由 `configs/plant_disease_39.yaml` 复制出 `configs/plant_disease_45.yaml`，
   `nc: 45`，在 names 末尾追加试点 6 类（id 39–44）；
2. 建 `new_annotations_pilot6/{images,labels}` 与空的 `image_credits.csv`（带表头）。

幂等：已存在且内容一致则跳过；不覆盖已有 45 类 yaml（除非内容完全一致）。
"""
from __future__ import annotations

import os
import pathlib

ROOT = pathlib.Path(os.environ.get('CROP_TRAINING_DIR', 'crop-disease-training'))
SRC_YAML = ROOT / 'configs' / 'plant_disease_39.yaml'
DST_YAML = ROOT / 'configs' / 'plant_disease_45.yaml'

PILOT_CLASSES = [
    ('39', 'Cucumber___Downy_mildew', '黄瓜霜霉病'),
    ('40', 'Cucumber___Powdery_mildew', '黄瓜白粉病'),
    ('41', 'Cucumber___Gray_mold', '黄瓜灰霉病'),
    ('42', 'Chinese_cabbage___Downy_mildew', '白菜霜霉病'),
    ('43', 'Chinese_cabbage___Soft_rot', '白菜软腐病'),
    ('44', 'Bean___Rust', '菜豆豇豆锈病'),
]

STAGING = ROOT / 'new_annotations_pilot6'


def build_yaml() -> int:
    if not SRC_YAML.exists():
        print('缺少', SRC_YAML)
        return 1
    text = SRC_YAML.read_text(encoding='utf-8')
    text = text.replace('nc: 39  # 类别数量 (0-38共39个类别)',
                        'nc: 45  # 类别数量 (0-44)：39 类基线 + 试点 6 类（第 622 批）')

    marker = "  'Tomato___Tomato_Yellow_Leaf_Curl_Virus' # 番茄黄化曲叶病毒\n]"
    if marker not in text:
        print('39 类 yaml 的结尾与预期不符，未生成（请人工确认）')
        return 1
    addition = "  'Tomato___Tomato_Yellow_Leaf_Curl_Virus', # 番茄黄化曲叶病毒（39）\n"
    for index, name, cn in PILOT_CLASSES:
        addition += f"  '{name}',  # {index} {cn}\n"
    addition += ']'
    text = text.replace(marker, addition, 1)

    if DST_YAML.exists():
        if DST_YAML.read_text(encoding='utf-8') == text:
            print('45 类 yaml 已存在且一致，跳过')
            return 0
        print('45 类 yaml 已存在但内容不同，未覆盖（请人工比对后决定）')
        return 1
    DST_YAML.write_text(text, encoding='utf-8')
    print('已生成', DST_YAML)
    return 0


def build_staging() -> int:
    for sub in ('images', 'labels'):
        (STAGING / sub).mkdir(parents=True, exist_ok=True)
    credits = STAGING / 'image_credits.csv'
    if not credits.exists():
        credits.write_text('文件名,来源 URL,作者,许可\n', encoding='utf-8-sig')
        print('已建', credits)
    readme = STAGING / 'README.md'
    if not readme.exists():
        readme.write_text(
            '# 试点 6 类补标目录（第 622 批）\n\n'
            '规范见内部归档的试点采集与标注规范（不随仓库分发）。\n\n'
            '```\nimages/  放原图（任意文件名，不得与 v2 已有重名）\n'
            'labels/  放同名 .txt，YOLO 格式：class_id cx cy w h（0~1 归一化）\n```\n\n'
            'class id：39 黄瓜霜霉 / 40 黄瓜白粉 / 41 黄瓜灰霉 / '
            '42 白菜霜霉 / 43 白菜软腐 / 44 菜豆锈病。\n\n'
            '外部图片逐张在 `image_credits.csv` 登记来源、作者、许可。\n\n'
            '自检（退出码 0 才算过）：\n\n'
            '```bash\n'
            'python src\\check_annotations.py --images new_annotations_pilot6\\images '
            '--labels new_annotations_pilot6\\labels --nc 45\n'
            'python src\\build_v3_dataset.py --new-annotations new_annotations_pilot6 --dry-run\n'
            '```\n',
            encoding='utf-8',
        )
        print('已建', readme)
    return 0


if __name__ == '__main__':
    raise SystemExit(build_yaml() or build_staging())
