"""
添加示例资讯（演示数据）—— **独立脚本版**（兼容旧入口）。

原来这里有一份与 management command 重复的 6 条假新闻（来源冒充农业农村部/中国农业科学院等）。
第 641 批起：**只保留一个数据源** —— 本脚本直接调用
`python manage.py add_sample_news`，示例内容全部明确标注「【示例】」+ 虚拟来源
「示例来源（本站演示数据）」，不再冒充真实机构。

⚠️ 不要在生产库上跑。护栏：DJANGO_DEBUG=False 时默认拒绝；确需执行设
ALLOW_DEMO_SEED=1（会透传 --force）。建超管的口令随机生成并打印一次。
"""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'crop_disease_backend.settings')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402


def create_sample_news():
    if not settings.DEBUG and os.environ.get('ALLOW_DEMO_SEED') != '1':
        raise SystemExit(
            '这是演示数据脚本，已拒绝在生产（DJANGO_DEBUG=False）环境执行。'
            '确实需要就设 ALLOW_DEMO_SEED=1。'
        )
    call_command('add_sample_news', force=not settings.DEBUG, verbosity=1)


if __name__ == '__main__':
    create_sample_news()
