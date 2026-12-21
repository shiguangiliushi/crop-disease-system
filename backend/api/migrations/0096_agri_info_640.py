"""第 641 批：把农技资讯的自有内容与旧文下架状态落成数据迁移（可重复执行）。

仅当库中已经有 News 记录时执行：
  · 生产 / 从备份恢复的旧库（含旧文或半改坏状态）→ 下架不合规旧文 + upsert 3 篇自有内容；
  · 全新空库 → 跳过（避免给测试库/全新安装塞演示数据；空库要种入请运行
    `python manage.py settle_agri_info`，或 `add_sample_news` 生成明确标注的示例）。
"""
from django.db import migrations


def apply_agri_info(apps, schema_editor):
    News = apps.get_model('api', 'News')
    if not News.objects.exists():
        return
    Pest = apps.get_model('api', 'PestInfo')
    User = apps.get_model('api', 'CustomUser')
    from api.agri_info_content import apply_agri_info_fix
    apply_agri_info_fix(News, Pest, User)


class Migration(migrations.Migration):
    dependencies = [
        ('api', '0095_opsassistantturn_source'),
    ]

    operations = [
        # reverse 不自动恢复旧状态（避免回滚时把外部来源重新发布）；需要回退请用 DB 备份
        migrations.RunPython(apply_agri_info, migrations.RunPython.noop),
    ]
