"""`load_kb --apply` 必须保住英文措施（第 596 批）

## 为什么钉这条

`PreventionMethod` 的重建方式是"先删该病害下全部措施，再按 JSON 写入"。
原来的 `create(pest=..., category=..., measure=...)` **不带 `measure_en`**，
于是每次重跑导入都会把英文措施清空 —— 中文界面毫无察觉，英文界面整段防治变回中文。

这类"重跑一次就丢数据"的问题不会报错，只会在某天有人切英文时才发现，
所以用测试把契约写死：

  · 中文没变 → 英文必须原样保留；
  · 中文变了 → 英文**不能**留（那是对不上的旧译文，留着比空着更危险）。
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase
from io import StringIO

from api.models import PestInfo, PreventionMethod


def _payload(chemical: str) -> dict:
    return {
        # `load_kb` 会核对 metadata 自述的条数与实际记录数（防"半份语料"导入）
        'metadata': {'version': 'test', 'disease_count': 1, 'healthy_count': 0},
        'records': [
            {
                'category': 'disease',
                'name': '番茄晚疫病',
                'scientific_name': 'Phytophthora infestans',
                'dimensions': {
                    '症状描述': '叶片水渍状病斑',
                    '发病规律': '冷凉高湿流行',
                    '化学防治': chemical,
                },
                'sources': [],
            }
        ]
    }


class LoadKbPreserveEnglishTests(TestCase):
    def setUp(self):
        self.pest = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
            symptoms='旧症状', description='旧规律',
        )
        PreventionMethod.objects.create(
            pest=self.pest, category='CHEMICAL',
            measure='发病初期喷甲霜灵 800 倍液', measure_en='Spray metalaxyl 800x at first sign.',
        )

    def _run(self, chemical: str):
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
            json.dump(_payload(chemical), fh, ensure_ascii=False)
            path = fh.name
        # 用内存 StringIO 接输出：不落临时文件，避免 Windows 上的句柄占用
        try:
            call_command('load_kb', '--apply', f'--json={path}', stdout=StringIO())
        finally:
            Path(path).unlink(missing_ok=True)

    def test_unchanged_measure_keeps_english(self):
        # JSON 里的中文与库里完全一致 → 英文措施必须保留
        self._run('发病初期喷甲霜灵 800 倍液')
        row = PreventionMethod.objects.get(pest=self.pest, category='CHEMICAL')
        self.assertEqual(row.measure, '发病初期喷甲霜灵 800 倍液')
        self.assertEqual(row.measure_en, 'Spray metalaxyl 800x at first sign.')

    def test_changed_measure_drops_stale_english(self):
        # 中文换成校准版 → 旧英文对不上新中文，必须清空
        self._run('发病初期用烯酰吗啉 1500 倍液，间隔 7 天')
        row = PreventionMethod.objects.get(pest=self.pest, category='CHEMICAL')
        self.assertIn('烯酰吗啉', row.measure)
        self.assertEqual(row.measure_en, '')
