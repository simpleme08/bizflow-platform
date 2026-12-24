from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('organization', '0011_clock_controls'),
    ]

    operations = [
        migrations.AddField(
            model_name='organization',
            name='attendance_location_retention_days',
            field=models.PositiveIntegerField(default=90),
        ),
    ]
