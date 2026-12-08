import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ('employees', '0005_validate_employee_document_uploads'),
        ('organization', '0011_clock_controls'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='TrainingCourse',
            fields=[
                ('id', models.UUIDField(primary_key=True, serialize=False, editable=False, default=uuid.uuid4)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('title', models.CharField(max_length=180)),
                ('category', models.CharField(blank=True, max_length=100)),
                ('description', models.TextField(blank=True)),
                ('learning_objectives', models.TextField(blank=True)),
                ('duration_minutes', models.PositiveIntegerField(default=60)),
                ('mandatory', models.BooleanField(default=False)),
                ('status', models.CharField(choices=[('DRAFT', 'Draft'), ('PUBLISHED', 'Published'), ('ARCHIVED', 'Archived')], default='DRAFT', max_length=12)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='created_training_courses', to=settings.AUTH_USER_MODEL)),
                ('instructor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='training_courses', to=settings.AUTH_USER_MODEL)),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='training_courses', to='organization.organization')),
            ],
            options={'ordering': ('title',)},
        ),
        migrations.AddConstraint(model_name='trainingcourse', constraint=models.CheckConstraint(condition=models.Q(('duration_minutes__gt', 0)), name='training_course_duration_positive')),
        migrations.CreateModel(
            name='TrainingSession',
            fields=[
                ('id', models.UUIDField(primary_key=True, serialize=False, editable=False, default=uuid.uuid4)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('starts_at', models.DateTimeField()),
                ('ends_at', models.DateTimeField()),
                ('capacity', models.PositiveIntegerField(blank=True, null=True)),
                ('location', models.CharField(blank=True, max_length=180)),
                ('delivery_mode', models.CharField(choices=[('IN_PERSON', 'In person'), ('VIRTUAL', 'Virtual'), ('SELF_PACED', 'Self-paced')], default='IN_PERSON', max_length=20)),
                ('meeting_url', models.URLField(blank=True)),
                ('status', models.CharField(choices=[('SCHEDULED', 'Scheduled'), ('COMPLETED', 'Completed'), ('CANCELLED', 'Cancelled')], default='SCHEDULED', max_length=12)),
                ('course', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sessions', to='training.trainingcourse')),
            ],
            options={'ordering': ('starts_at',)},
        ),
        migrations.AddConstraint(model_name='trainingsession', constraint=models.CheckConstraint(condition=models.Q(('ends_at__gt', models.F('starts_at'))), name='training_session_end_after_start')),
        migrations.AddConstraint(model_name='trainingsession', constraint=models.CheckConstraint(condition=models.Q(('capacity__isnull', True), ('capacity__gt', 0), _connector='OR'), name='training_session_capacity_positive')),
        migrations.CreateModel(
            name='TrainingEnrollment',
            fields=[
                ('id', models.UUIDField(primary_key=True, serialize=False, editable=False, default=uuid.uuid4)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('status', models.CharField(choices=[('NOMINATED', 'Nominated'), ('ENROLLED', 'Enrolled'), ('WAITLISTED', 'Waitlisted'), ('COMPLETED', 'Completed'), ('CANCELLED', 'Cancelled')], default='ENROLLED', max_length=12)),
                ('enrolled_at', models.DateTimeField(blank=True, null=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('attendance_minutes', models.PositiveIntegerField(default=0)),
                ('assessment_score', models.DecimalField(blank=True, decimal_places=2, max_digits=7, null=True)),
                ('feedback', models.TextField(blank=True)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='training_enrollments', to='employees.employee')),
                ('nominated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='training_nominations', to=settings.AUTH_USER_MODEL)),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='enrollments', to='training.trainingsession')),
            ],
            options={'ordering': ('-created_at',)},
        ),
        migrations.AddConstraint(model_name='trainingenrollment', constraint=models.UniqueConstraint(fields=('session', 'employee'), name='unique_training_session_employee')),
        migrations.AddConstraint(model_name='trainingenrollment', constraint=models.CheckConstraint(condition=models.Q(('assessment_score__isnull', True), models.Q(('assessment_score__gte', 0), ('assessment_score__lte', 100)), _connector='OR'), name='training_assessment_score_range')),
    ]
