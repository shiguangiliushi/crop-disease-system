"""第 641 批：核对/订正农技资讯数据（幂等，可重复执行，不触发订阅通知）。

用法：
    python manage.py settle_agri_info --dry-run
    python manage.py settle_agri_info

做三件事（同 `api/agri_info_content.py`）：
1. 下架任何「已发布但不合规」的旧资讯（非本站编辑整理 / 非 tech、notice 分类 / 历史外部来源 id）；
2. upsert 3 篇自有农技资讯（「农技资讯」栏目说明、手机拍照识别与补拍指南、苹果黑腐病冬季清园与生长季防治要点）；
3. 只走 ORM，不调用 `notify_news_subscribers()`，不打扰订阅用户；不删除任何历史记录。
"""
from django.core.management.base import BaseCommand

from api.models import CustomUser, News, PestInfo
from api.agri_info_content import apply_agri_info_fix


class Command(BaseCommand):
    help = '核对/订正农技资讯：下架不合规旧文、确保 3 篇自有内容已发布（幂等、无通知）'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只打印计划，不写数据库')

    def handle(self, *args, **options):
        summary = apply_agri_info_fix(
            News, PestModel=PestInfo, UserModel=CustomUser, dry_run=options['dry_run'],
        )
        mode = 'DRY-RUN' if summary['dry_run'] else 'APPLIED'
        self.stdout.write(self.style.SUCCESS(f'[{mode}] settle_agri_info'))
        self.stdout.write(f"  before published: {[(i, t[:28], c, s) for i, t, c, s in summary['before_published']]}")
        self.stdout.write(f"  unpublished old/invalid ids: {summary['unpublished_ids']}")
        self.stdout.write(f"  created: {summary['created']} | updated ids: {summary['updated_ids']}")
        self.stdout.write(f"  after published: {[(i, t[:28], c, s) for i, t, c, s in summary['published_after']]}")
