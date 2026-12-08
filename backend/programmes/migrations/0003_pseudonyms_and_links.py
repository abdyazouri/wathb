# Pseudonyms for workers of OPEN programmes (via_task); one valid set-password link per member (link_issued_at).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('programmes', '0002_simple_programmes'),
    ]

    operations = [
        migrations.AddField(
            model_name='eligibleworker',
            name='via_task',
            field=models.BooleanField(default=False, help_text="Not on the institution's list: added at the worker's first accepted task in an OPEN programme, only to give them a pseudonym. Never makes a worker eligible."),
        ),
        migrations.AddField(
            model_name='institutionmember',
            name='link_issued_at',
            field=models.DateTimeField(blank=True, help_text="When the latest set-password link was issued; part of the link's token, so issuing a new link invalidates every earlier unused one.", null=True),
        ),
    ]
