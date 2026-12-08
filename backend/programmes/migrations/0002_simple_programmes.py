# Simple programmes: funding path, category, operating days, eligibility, per-business weekly cap.

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('programmes', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='programme',
            name='category',
            field=models.CharField(blank=True, help_text='A JobCategory value.', max_length=20),
        ),
        migrations.AddField(
            model_name='programme',
            name='eligibility',
            # Existing programmes keep today's behaviour (LIST); new ones default to OPEN (AlterField below).
            field=models.CharField(choices=[('LIST', 'قائمة المؤسسة فقط'), ('OPEN', 'مفتوح لكل عامل موثّق')], default='LIST', help_text="LIST: only workers on the institution's list. OPEN: any verified worker.", max_length=10),
        ),
        migrations.AlterField(
            model_name='programme',
            name='eligibility',
            field=models.CharField(choices=[('LIST', 'قائمة المؤسسة فقط'), ('OPEN', 'مفتوح لكل عامل موثّق')], default='OPEN', help_text="LIST: only workers on the institution's list. OPEN: any verified worker.", max_length=10),
        ),
        migrations.AddField(
            model_name='programme',
            name='funding_path',
            field=models.CharField(choices=[('FUND', 'صندوق وَثْب'), ('INSTITUTION_INDIRECT', 'مؤسسة، عبر المنشأة'), ('INSTITUTION_DIRECT', 'مؤسسة، مباشرة')], default='INSTITUTION_INDIRECT', help_text='FUND exactly when the institution is a WATHB_FUND.', max_length=30),
        ),
        migrations.AddField(
            model_name='programme',
            name='operating_days_per_week',
            field=models.PositiveSmallIntegerField(default=6, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(7)]),
        ),
        migrations.AddField(
            model_name='programmebusiness',
            name='weekly_cap',
            field=models.PositiveIntegerField(blank=True, help_text="Most supported days in one week: the business's capacity × the programme's operating days, set when it joins. Empty: the programme-wide cap, if any.", null=True),
        ),
        migrations.AlterField(
            model_name='institution',
            name='kind',
            field=models.CharField(choices=[('ASSOCIATION', 'جمعية'), ('NGO', 'منظمة غير حكومية'), ('INTERNATIONAL', 'منظمة دولية'), ('WATHB_FUND', 'صندوق وَثْب'), ('OTHER', 'أخرى')], default='ASSOCIATION', max_length=20),
        ),
    ]
