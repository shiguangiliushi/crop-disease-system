import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase

from api.management.commands.apply_kb_en_additions import _missing_numbers, numbers_in
from api.models import PestInfo, PreventionMethod

ENTRY = {
    'identifier': 'cucumber_downy_mildew',
    'name': '黄瓜霜霉病',
    'name_en': 'Cucumber downy mildew',
    'crop_type_en': 'Cucumber',
}

SYMPTOMS_ZH = '叶背出现灰黑霉层，10～20倍放大镜可见；相对湿度85%以上发病快。'
DESCRIPTION_ZH = '产孢适温15～30 ℃，叶面连续湿润最短45分钟即可侵染。'


class ApplyKbEnAdditionsTests(TestCase):
    def setUp(self):
        self.pest = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            symptoms=SYMPTOMS_ZH, description=DESCRIPTION_ZH)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, entries):
        path = Path(self.tmp.name) / 'en.json'
        path.write_text(json.dumps({'entries': entries}, ensure_ascii=False), encoding='utf-8')
        return str(path)

    def test_apply_writes_non_empty_fields_only(self):
        path = self._write([{**ENTRY, 'symptoms_en': ''}])
        call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=StringIO())
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.name_en, 'Cucumber downy mildew')
        self.assertEqual(self.pest.crop_type_en, 'Cucumber')
        # 留空 = 未译，不能拿中文凑数
        self.assertEqual(self.pest.symptoms_en, '')

    def test_dry_run_does_not_write(self):
        path = self._write([ENTRY])
        call_command('apply_kb_en_additions', '--dry-run', '--json', path, stdout=StringIO())
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.name_en, '')

    def test_chinese_residue_is_rejected(self):
        path = self._write([{**ENTRY, 'name_en': '黄瓜霜霉病（没译）'}])
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=out)
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.name_en, '', '含中文的英文值不能写进库')

    def test_missing_numbers_are_rejected(self):
        """中文写了 85%，英文漏掉 85 —— 英文用户就会按错的标准判断。"""
        bad = ('Grey-black mould on the lower surface, visible with a 10-20x lens; '
               'disease develops fast at high humidity.')
        path = self._write([{**ENTRY, 'symptoms_en': bad}])
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=out)
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.symptoms_en, '')
        self.assertIn('数字对不上', out.getvalue())

    def test_numbers_in_normalizes_fullwidth(self):
        self.assertEqual(numbers_in('１０～２０倍'), {'10', '20'})

    def test_missing_numbers_helper(self):
        missing = _missing_numbers(self.pest, 'symptoms_en',
                                   'Grey mould, 10-20x lens, humidity above 85%.')
        self.assertEqual(missing, set())
        missing = _missing_numbers(self.pest, 'symptoms_en', 'Grey mould only.')
        self.assertEqual(missing, {'10', '20', '85'})

    def test_unmatched_identifier_reported(self):
        path = self._write([ENTRY, {**ENTRY, 'identifier': 'not_in_db'}])
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=out)
        self.assertIn('未匹配 1 条', out.getvalue())

    def test_second_run_is_idempotent(self):
        path = self._write([ENTRY])
        call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=StringIO())
        out = StringIO()
        call_command('apply_kb_en_additions', '--dry-run', '--json', path, stdout=out)
        self.assertIn('将更新 0 条词条', out.getvalue())

    def test_requires_explicit_mode(self):
        path = self._write([ENTRY])
        with self.assertRaises(CommandError):
            call_command('apply_kb_en_additions', '--json', path, stdout=StringIO())

class MethodTranslationTests(TestCase):
    """防治措施英文（第 616 批）：按「词条 + 类别」定位，数字必须与中文对齐。"""

    def setUp(self):
        self.pest = PestInfo.objects.create(
            name='番茄晚疫病', crop_type='番茄', english_identifier='tomato_late_blight',
            symptoms='x', description='y')
        self.measure = PreventionMethod.objects.create(
            pest=self.pest, category='CHEMICAL',
            measure='每隔5-7天1次，连喷2-3次，72%霜脲氰·锰锌600-800倍液（安全间隔期14天）。',
        )
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, methods):
        path = Path(self.tmp.name) / 'en_methods.json'
        path.write_text(json.dumps({'methods': methods}, ensure_ascii=False), encoding='utf-8')
        return str(path)

    def test_writes_measure_en(self):
        path = self._write([{
            'pest_identifier': 'tomato_late_blight', 'category': 'CHEMICAL',
            'measure_en': 'Spray 1 time every 5-7 days for 2-3 sprays; 72% cymoxanil + mancozeb at '
                          '600-800x (pre-harvest interval 14 days).',
        }])
        call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=StringIO())
        self.measure.refresh_from_db()
        self.assertIn('5-7 days', self.measure.measure_en)

    def test_missing_measure_number_is_rejected(self):
        path = self._write([{
            'pest_identifier': 'tomato_late_blight', 'category': 'CHEMICAL',
            'measure_en': 'Spray every week; 72% cymoxanil + mancozeb (pre-harvest interval 14 days).',
        }])
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=out)
        self.measure.refresh_from_db()
        self.assertEqual(self.measure.measure_en, '')
        self.assertIn('防治数字不符', out.getvalue())

    def test_unknown_category_reported(self):
        path = self._write([{
            'pest_identifier': 'tomato_late_blight', 'category': 'NOPE', 'measure_en': 'x',
        }])
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=out)
        self.assertIn('防治未匹配 1 条', out.getvalue())

    def test_measure_rerun_is_idempotent(self):
        path = self._write([{
            'pest_identifier': 'tomato_late_blight', 'category': 'CHEMICAL',
            'measure_en': 'Spray 1 time every 5-7 days for 2-3 sprays; 72% cymoxanil + mancozeb at '
                          '600-800x (pre-harvest interval 14 days).',
        }])
        call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=StringIO())
        out = StringIO()
        call_command('apply_kb_en_additions', '--dry-run', '--json', path, stdout=out)
        self.assertIn('将更新 0 条防治', out.getvalue())
    def test_index_targets_second_measure_of_same_category(self):
        """同一词条同类别有多条时（健康番茄两条 AGRICULTURAL），用 index 区分。"""
        second = PreventionMethod.objects.create(
            pest=self.pest, category='CHEMICAL',
            measure='第二次防治：间隔10-14天1次，连喷2次。',
        )
        path = self._write([{
            'pest_identifier': 'tomato_late_blight', 'category': 'CHEMICAL', 'index': 1,
            'measure_en': 'Second programme: 1 spray every 10-14 days for 2 sprays.',
        }])
        call_command('apply_kb_en_additions', '--apply', '--json', path, stdout=StringIO())
        second.refresh_from_db()
        self.measure.refresh_from_db()
        self.assertIn('10-14 days', second.measure_en)
        self.assertEqual(self.measure.measure_en, '', 'index=1 不该动第一条')
