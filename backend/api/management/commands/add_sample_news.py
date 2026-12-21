"""
添加示例资讯（演示数据，**全部为明确标注的示例内容 + 虚拟来源**）

⚠️ 不要在生产库上跑。它会：
  · 写入 3 条【示例】资讯 —— 标题以「【示例】」开头、来源为「示例来源（本站演示数据）」，
    正文开头写明「示例内容·非真实资讯」；**不再冒充农业农村部/中国农业科学院等真实机构**；
  · 库里没有超管时顺手建一个超管账号（口令由 --admin-password 指定，或随机生成只打印一次）。

护栏：DJANGO_DEBUG=False（生产）时默认拒绝执行；确需执行加 --force。
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model

from api.models import News

import secrets

SAMPLE_SOURCE = '示例来源（本站演示数据）'
SAMPLE_SOURCE_EN = 'Demo source (sample content)'


class Command(BaseCommand):
    help = 'Adds sample news articles to the database（演示数据：明确标注示例内容 + 虚拟来源，禁止在生产库运行）'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true',
                            help='DEBUG=False 时也允许执行（生产库勿用）')
        parser.add_argument('--admin-password', default=None,
                            help='需要新建超管时使用的口令；不传则随机生成并打印一次')

    def handle(self, *args, **options):
        if not settings.DEBUG and not options['force']:
            raise CommandError(
                '这是演示数据命令，已拒绝在生产（DJANGO_DEBUG=False）环境执行。'
                '确实需要就加 --force。'
            )
        User = get_user_model()

        admin_user = User.objects.filter(is_superuser=True).first()
        if not admin_user:
            password = options['admin_password'] or secrets.token_urlsafe(16)
            admin_user = User.objects.create_superuser(
                username='admin', email='admin@example.com', password=password,
            )
            self.stdout.write(self.style.SUCCESS('Created admin user'))
            self.stdout.write(self.style.WARNING(
                f'admin 口令：{password}（**只显示这一次**，请立刻保存）'
            ))

        sample_news = [
            {
                'title': '【示例】本站演示：农技资讯内容说明',
                'content': '【示例内容·非真实资讯】本文仅用于演示农技资讯的列表、详情与分类展示，不代表任何真实机构、政策或农事建议。演示环境之外请以本站正式发布的编辑整理内容为准。',
                'source': SAMPLE_SOURCE,
                'category': 'notice',
            },
            {
                'title': '【示例】本站演示：田间拍照识别小贴士',
                'content': '【示例内容·非真实资讯】拍摄时让叶片占满画面、病斑清晰可见；顺光拍摄，避开阴影反光。低置信度时可按结果页提示补拍近景、叶背或整株。本文仅用于演示，不构成诊断或用药建议。',
                'source': SAMPLE_SOURCE,
                'category': 'tech',
            },
            {
                'title': '【示例】本站演示：冬季清园要点（演示）',
                'content': '【示例内容·非真实资讯】休眠期结合修剪清除病僵果、死枝与病残体，集中处理。本文仅用于演示资讯详情、目录与关联病害展示；具体农事操作请以当地植保部门指导为准。',
                'source': SAMPLE_SOURCE,
                'category': 'tech',
            },
        ]

        for news_data in sample_news:
            news, created = News.objects.get_or_create(
                title=news_data['title'],
                defaults={
                    'content': news_data['content'],
                    'source': news_data['source'],
                    'source_en': SAMPLE_SOURCE_EN,
                    'category': news_data['category'],
                    'is_published': True,
                    'author': admin_user,
                },
            )
            if created:
                self.stdout.write(self.style.SUCCESS(f'Successfully added sample news: {news.title}'))
            else:
                self.stdout.write(self.style.WARNING(f'News already exists: {news.title}'))

        self.stdout.write(self.style.SUCCESS('Successfully added sample news articles (clearly marked demo content)'))
