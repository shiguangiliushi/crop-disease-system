"""`attach_pest_images` 的匹配与落盘规则（第 602 批）

百科有 27 条词条没配图。挂图最容易出的错**不是技术错误，是挂错行**
（黄瓜霜霉病挂成白粉病，肉眼很难发现），所以这里把规则钉死：

  · 序号前缀 → 词条（序号 = 按名称排序的次序）；
  · 文件名含词条名 → 词条（取最长匹配，避免"霜霉病"抢走"黄瓜霜霉病"）；
  · 匹配不上 / 一个文件对多条 / 多条对一个文件 → **不写**，进未匹配或歧义列表。
"""
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from api.management.commands.attach_pest_images import resolve
from api.models import PestInfo


class ResolveTests(TestCase):
    def setUp(self):
        self.apple = PestInfo.objects.create(
            name='苹果黑星病', crop_type='苹果', english_identifier='apple_scab', symptoms='x', description='y')
        self.cucumber = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            symptoms='x', description='y')
        self.cucumber_pm = PestInfo.objects.create(
            name='黄瓜白粉病', crop_type='黄瓜', english_identifier='cucumber_powdery_mildew',
            symptoms='x', description='y')

    def test_name_wins_over_number(self):
        """文件名里的数字可能是"名称排序序号"也可能是"数据库 id"，两者会错位。

        实测：本地 id 40 是黄瓜霜霉病，生产 id 45 才是同一条 —— 按数字硬匹配会挂错图。
        所以**名称优先**；数字只在整个文件名里没有词条名时兜底。
        """
        order = list(PestInfo.objects.order_by('name'))
        wrong_index = order.index(self.cucumber_pm) + 1   # 故意给一个"别的词条"的序号
        result = resolve([Path(f'{wrong_index}_黄瓜霜霉病.jpg')])
        self.assertEqual(len(result.plans), 1)
        self.assertEqual(result.plans[0].pest, self.cucumber, '名称应压过错误的序号')

    def test_number_is_fallback_when_no_name(self):
        order = list(PestInfo.objects.order_by('name'))
        index = order.index(self.cucumber) + 1
        result = resolve([Path(f'{index}.jpg')])
        self.assertEqual(len(result.plans), 1)
        self.assertEqual(result.plans[0].pest, self.cucumber)

    def test_match_by_entry_name_prefers_longest(self):
        # 「黄瓜白粉病」必须命中白粉病，不能被「霜霉病」相关的短名抢走
        result = resolve([Path('黄瓜白粉病-叶面.jpg')])
        self.assertEqual(len(result.plans), 1)
        self.assertEqual(result.plans[0].pest, self.cucumber_pm)


    def test_match_by_english_identifier(self):
        """文件名就是 english_identifier 时也能命中（运维整理后的命名）。"""
        result = resolve([Path('cucumber_downy_mildew.jpg')])
        self.assertEqual(len(result.plans), 1)
        self.assertEqual(result.plans[0].pest, self.cucumber)

    def test_unmatched_is_reported_not_guessed(self):
        result = resolve([Path('完全无关的文件名.jpg')])
        self.assertEqual(result.plans, [])
        self.assertEqual(len(result.unmatched), 1)

    def test_same_entry_twice_is_ambiguous(self):
        # 两个文件都说自己是「黄瓜霜霉病」→ 不猜谁对，两个都不写
        result = resolve([Path('黄瓜霜霉病1.jpg'), Path('黄瓜霜霉病2.jpg')])
        self.assertEqual(len(result.plans), 0)
        self.assertEqual(len(result.ambiguous), 1, '应把这一组报成一条歧义')

    def test_target_name_uses_identifier(self):
        result = resolve([Path('黄瓜霜霉病.jpg')])
        self.assertEqual(result.plans[0].target_name, 'cucumber_downy_mildew.jpg')


class CommandTests(TestCase):
    def setUp(self):
        self.pest = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            symptoms='x', description='y')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / 'media'
        self.media.mkdir()
        self.img_dir = Path(self.tmp.name) / 'imgs'
        self.img_dir.mkdir()
        (self.img_dir / '黄瓜霜霉病.jpg').write_bytes(b'\xff\xd8\xff\xe0fake-jpeg')

    @override_settings()
    def _settings(self):
        pass

    def test_dry_run_does_not_write(self):
        with override_settings(MEDIA_ROOT=str(self.media)):
            call_command('attach_pest_images', '--dir', str(self.img_dir), '--dry-run',
                         stdout=open(Path(self.tmp.name) / 'out1.txt', 'w'))
            self.pest.refresh_from_db()
            self.assertFalse(self.pest.image)
            self.assertFalse((self.media / 'pest_images').exists())

    def test_apply_copies_and_updates(self):
        with override_settings(MEDIA_ROOT=str(self.media)):
            call_command('attach_pest_images', '--dir', str(self.img_dir), '--apply',
                         stdout=open(Path(self.tmp.name) / 'out2.txt', 'w'))
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.image.name, 'pest_images/cucumber_downy_mildew.jpg')
        self.assertTrue((self.media / 'pest_images' / 'cucumber_downy_mildew.jpg').exists())

    def test_rerun_is_idempotent(self):
        with override_settings(MEDIA_ROOT=str(self.media)):
            for name in ('out3.txt', 'out4.txt'):
                call_command('attach_pest_images', '--dir', str(self.img_dir), '--apply',
                             stdout=open(Path(self.tmp.name) / name, 'w'))
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.image.name, 'pest_images/cucumber_downy_mildew.jpg')
        # 第二遍不该再产生一份文件
        files = list((self.media / 'pest_images').iterdir())
        self.assertEqual(len(files), 1)

class DetachAndInPlaceTests(TestCase):
    """撤图与"文件已在 MEDIA_ROOT"两种运维路径（第 604 批）。"""

    def setUp(self):
        self.pest = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            symptoms='x', description='y')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / 'media'
        self.media.mkdir()

    def test_detach_clears_image_but_keeps_file(self):
        images = self.media / 'pest_images'
        images.mkdir()
        (images / 'cucumber_downy_mildew.jpg').write_bytes(b'x')
        self.pest.image.name = 'pest_images/cucumber_downy_mildew.jpg'
        self.pest.save(update_fields=['image'])

        with override_settings(MEDIA_ROOT=str(self.media)):
            call_command('attach_pest_images', '--detach', 'cucumber_downy_mildew', '--apply',
                         stdout=open(Path(self.tmp.name) / 'd1.txt', 'w'))
        self.pest.refresh_from_db()
        self.assertFalse(self.pest.image)
        self.assertTrue((images / 'cucumber_downy_mildew.jpg').exists(), '文件应保留，便于换图')

    def test_in_place_updates_db_without_copying(self):
        images_dir = self.media / 'pest_images'
        images_dir.mkdir()
        (images_dir / '黄瓜霜霉病.jpg').write_bytes(b'x')
        with override_settings(MEDIA_ROOT=str(self.media)):
            call_command('attach_pest_images', '--dir', str(images_dir), '--in-place', '--apply',
                         stdout=open(Path(self.tmp.name) / 'd2.txt', 'w'))
        self.pest.refresh_from_db()
        self.assertEqual(self.pest.image.name, 'pest_images/cucumber_downy_mildew.jpg')

class AlreadyMountedNoiseTests(TestCase):
    """扫整个 media 目录时，旧图不该被报成"未匹配"（第 607 批）。

    实测扫 `media/pest_images` 会列出 38 条 `image_*.JPG` 未匹配 ——
    它们是老词条**正在用**的图，不是待挂的新图。混在"未匹配"里会让人以为
    有 38 张没对上号，运维时得逐条排除。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / 'media'
        images = self.media / 'pest_images'
        images.mkdir(parents=True)

        # 老词条：图名是存储随机串，文件名里没有词条名
        self.old = PestInfo.objects.create(
            name='苹果黑星病', crop_type='苹果', english_identifier='apple_scab',
            symptoms='x', description='y')
        (images / 'image_8_abc.JPG').write_bytes(b'x')
        self.old.image.name = 'pest_images/image_8_abc.JPG'
        self.old.save(update_fields=['image'])

        # 待挂的新词条
        self.new = PestInfo.objects.create(
            name='黄瓜霜霉病', crop_type='黄瓜', english_identifier='cucumber_downy_mildew',
            symptoms='x', description='y')
        (images / '黄瓜霜霉病.jpg').write_bytes(b'x')
        self.images = images

    def test_old_image_reported_separately_not_unmatched(self):
        buf = StringIO()
        with override_settings(MEDIA_ROOT=str(self.media)):
            call_command('attach_pest_images', '--dir', str(self.images),
                         '--in-place', '--dry-run', stdout=buf)
        out = buf.getvalue()
        self.assertIn('已挂载的旧图', out)
        self.assertNotIn('image_8_abc.JPG：词条名与序号都没匹配上', out)
        self.assertIn('未匹配 0 个', out)
