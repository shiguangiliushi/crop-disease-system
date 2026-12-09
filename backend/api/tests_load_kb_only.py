"""`load_kb --only` 的测试（第 465 批）。

## 为什么要有 `--only`

`load_kb --apply` 是**有损重写**：删掉每个词条名下的旧防治，再用 JSON 覆盖。
不加限制就会把 38 条全重写一遍 —— 而 2026-11-29 那次只想更新 8 条（补剂量），
dry-run 显示"将被替换 130 条"，风险面远大于收益。

所以加了 `--only 名字1,名字2`：只处理这几条，其余原样不动。名字写错要**直接报错**，
而不是静默跳过（静默跳过会让人以为"已经更新了"）。
"""
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase

KB_JSON = Path(__file__).resolve().parents[2] / 'docs' / 'knowledge_base' / '作物病害知识库_校准版.json'


class LoadKbOnlyTests(TestCase):   # 命令要查库，不能用 SimpleTestCase
    def test_only_filters_to_named_records(self):
        buf = StringIO()
        call_command('load_kb', '--dry-run', '--json', str(KB_JSON),
                     '--only', '苹果黑星病,苹果黑腐病', stdout=buf)
        out = buf.getvalue()
        self.assertIn('--only 生效：只处理 2 条', out)
        # 只比对这两条：报告里不该出现别的词条名
        self.assertIn('苹果黑星病', out)
        self.assertNotIn('番茄晚疫病', out)

    def test_only_unknown_name_raises(self):
        with self.assertRaises(CommandError) as ctx:
            call_command('load_kb', '--dry-run', '--json', str(KB_JSON),
                         '--only', '这个病不存在', stdout=StringIO())
        self.assertIn('--only 未知词条', str(ctx.exception))

    def test_without_only_processes_all(self):
        buf = StringIO()
        call_command('load_kb', '--dry-run', '--json', str(KB_JSON), stdout=buf)
        out = buf.getvalue()
        self.assertNotIn('--only 生效', out)
        # 不写死条数：语料会扩（38 → 65 → …），写死只会让这条测试随语料更新而红。
        # 断言的是"读到了整份语料"，用实际记录数比对。
        import json

        total = len(json.loads(KB_JSON.read_text(encoding='utf-8'))['records'])
        self.assertIn(f'{total} 条记录', out)
