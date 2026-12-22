"""第 645 批：把 OpsAssistantTurn.usage 的 token 冗余成整数字段，并回填历史记录。"""
from django.db import migrations, models


def backfill_tokens(apps, schema_editor):
    Turn = apps.get_model('api', 'OpsAssistantTurn')
    for row in Turn.objects.all().only('id', 'usage').iterator():
        usage = row.usage if isinstance(row.usage, dict) else {}
        try:
            prompt = max(0, int(usage.get('prompt_tokens') or 0))
            completion = max(0, int(usage.get('completion_tokens') or 0))
        except (TypeError, ValueError):
            continue
        if prompt or completion:
            Turn.objects.filter(pk=row.pk).update(
                prompt_tokens=prompt, completion_tokens=completion,
            )


class Migration(migrations.Migration):
    dependencies = [
        ('api', '0096_agri_info_640'),
    ]

    operations = [
        migrations.AddField(
            model_name='opsassistantturn',
            name='prompt_tokens',
            field=models.PositiveIntegerField(default=0, verbose_name='输入 token'),
        ),
        migrations.AddField(
            model_name='opsassistantturn',
            name='completion_tokens',
            field=models.PositiveIntegerField(default=0, verbose_name='输出 token'),
        ),
        migrations.RunPython(backfill_tokens, migrations.RunPython.noop),
    ]
