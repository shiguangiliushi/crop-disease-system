p = r'D:\新建文件夹\crop-disease-system\backend\api\tests_training_export.py'
s = open(p, encoding='utf-8').read()
old = """    def test_sample_without_correction_is_excluded(self):
        archive = self._zip(self.client_admin.get(URL, {'verify_status': 'all'}))
        manifest = archive.read('manifest.csv').decode('utf-8-sig')
        self.assertNotIn(str(self.no_correction.id) + ',', manifest)"""
new = """    def test_sample_without_correction_is_excluded(self):
        archive = self._zip(self.client_admin.get(URL, {'verify_status': 'all'}))
        manifest = archive.read('manifest.csv').decode('utf-8-sig')
        rows = list(csv.DictReader(io.StringIO(manifest)))
        ids = {row['feedback_id'] for row in rows}
        self.assertNotIn(str(self.no_correction.id), ids)
        self.assertIn(str(self.sample.id), ids)"""
assert old in s, 'assert block not found'
s = s.replace(old, new, 1)
s = s.replace('import io\nimport zipfile', 'import csv\nimport io\nimport zipfile', 1)
open(p, 'w', encoding='utf-8').write(s)
print('test fixed')