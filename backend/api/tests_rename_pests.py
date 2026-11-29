"""词条改名命令（第 467 批）的测试。

## 钉住四件事

1. **DB 与 JSON 一起改**：只改一边，`load_kb` 下次就会报"未匹配"（名字是连接键）；
2. **默认 dry-run**：不动库也不动文件；
3. **重名检查**：同作物下已有同名词条时拒绝（`PestInfo` 对 `(name, crop_type)` 唯一）；
4. **id 不变**：识别记录与纠错反馈引用的是 id，改名不影响它们。
"""
import json
import shutil
import tempfile
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase

from .models import DetectionHistory, PestInfo

KB_JSON = Path(__file__).resolve().parents[2] / 'docs' / 'knowledge_base' / '作物病害知识库_校准版.json'


class RenamePestsTests(TestCase):
    def setUp(self):
        #: 拷一份临时 JSON —— 测试绝不能改仓库里的正本
        self.tmpdir = tempfile.mkdtemp()
        self.json_path = Path(self.tmpdir) / 'kb.json'
        shutil.copyfile(KB_JSON, self.json_path)

        self.pest = PestInfo.objects.create(
            name='葡萄叶枯病', crop_type='葡萄', english_identifier='grape_leaf_blight',
        )

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _rename(self, *extra):
        call_command('rename_pests', '--map', '葡萄叶枯病=葡萄大褐斑病',
                     '--json', str(self.json_path), *extra)

    def test_dry_run_changes_nothing(self):
        before = json.loads(self.json_path.read_text(encoding='utf-8'))
        self._rename()
        self.pest.refresh_from_db()
        after = json.loads(self.json_path.read_text(encoding='utf-8'))
        self.assertEqual(self.pest.name, '葡萄叶枯病')
        self.assertEqual(before['records'], after['records'])

    def test_apply_renames_db_and_json(self):
        self._rename('--apply')
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.name, '葡萄大褐斑病')

        payload = json.loads(self.json_path.read_text(encoding='utf-8'))
        names = {item['name'] for item in payload['records']}
        self.assertIn('葡萄大褐斑病', names)
        self.assertNotIn('葡萄叶枯病', names)

    def test_conflict_with_same_crop_is_refused(self):
        PestInfo.objects.create(
            name='葡萄大褐斑病', crop_type='葡萄', english_identifier='grape_leaf_blight_dup',
        )
        with self.assertRaises(CommandError):
            self._rename('--apply')
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.name, '葡萄叶枯病', '冲突时不能改')

    def test_missing_json_raises_with_hint(self):
        with self.assertRaises(CommandError) as ctx:
            call_command('rename_pests', '--map', '葡萄叶枯病=葡萄大褐斑病',
                         '--json', '/tmp/definitely-missing.json')
        self.assertIn('docker compose cp', str(ctx.exception))

    def test_detection_reference_survives_rename(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user(username='rename_user', password='pw123456')
        history = DetectionHistory.objects.create(
            user=user, image='detection_history/x.png', detection_result='葡萄叶枯病',
            confidence=0.8, pest_info=self.pest,
        )
        self._rename('--apply')
        history.refresh_from_db()
        self.assertEqual(history.pest_info_id, self.pest.pk, '识别记录的引用不能断')
