import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def backfill_schedule_exception_states(apps, schema_editor):
    ScheduleException = apps.get_model('workforce', 'ScheduleException')
    for exception in ScheduleException.objects.filter(approved=True).iterator():
        exception.status = 'APPROVED'
        exception.decided_by_id = exception.approved_by_id
        exception.decision_note = 'Migrated from legacy approved flag; original decision timestamp unavailable.'
        exception.save(update_fields=('status', 'decided_by', 'decision_note'))


class Migration(migrations.Migration):
    dependencies = [
        ('workforce', '0004_schedule_rule_exception_cover_shift'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='scheduleexception',
            name='status',
            field=models.CharField(
                choices=[('PENDING', 'Pending'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('CANCELLED', 'Cancelled')],
                default='PENDING',
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name='scheduleexception',
            name='decision_note',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name='scheduleexception',
            name='decided_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='scheduleexception',
            name='decided_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='decided_schedule_exceptions',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddIndex(
            model_name='scheduleexception',
            index=models.Index(fields=['employee', 'work_date', 'status'], name='schedule_exc_emp_dt_status'),
        ),
        migrations.RunPython(backfill_schedule_exception_states, migrations.RunPython.noop),
    ]
