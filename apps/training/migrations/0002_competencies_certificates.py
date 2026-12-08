import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('training', '0001_initial')]
    operations = [
        migrations.AddField(
            model_name='trainingcourse',
            name='certificate_valid_days',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='TrainingCompetency',
            fields=[
                ('id', models.UUIDField(primary_key=True, serialize=False, editable=False, default=uuid.uuid4)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('name', models.CharField(max_length=120)),
                ('description', models.TextField(blank=True)),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='training_competencies', to='organization.organization')),
            ],
            options={'ordering': ('name',)},
        ),
        migrations.AddConstraint(
            model_name='trainingcompetency',
            constraint=models.UniqueConstraint(fields=('organization', 'name'), name='unique_training_competency_per_org'),
        ),
        migrations.AddField(
            model_name='trainingcourse',
            name='competencies',
            field=models.ManyToManyField(blank=True, related_name='courses', to='training.trainingcompetency'),
        ),
        migrations.CreateModel(
            name='EmployeeCompetency',
            fields=[
                ('id', models.UUIDField(primary_key=True, serialize=False, editable=False, default=uuid.uuid4)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('proficiency', models.PositiveSmallIntegerField(choices=[(1, 'Awareness'), (2, 'Basic'), (3, 'Working'), (4, 'Advanced'), (5, 'Expert')], default=1)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='competencies', to='employees.employee')),
                ('competency', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='employee_competencies', to='training.trainingcompetency')),
                ('source_enrollment', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='competency_awards', to='training.trainingenrollment')),
                ('verified_at', models.DateTimeField(blank=True, null=True)),
                ('verified_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='verified_employee_competencies', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='employeecompetency',
            constraint=models.UniqueConstraint(fields=('employee', 'competency'), name='unique_employee_competency'),
        ),
        migrations.CreateModel(
            name='TrainingCertificate',
            fields=[
                ('id', models.UUIDField(primary_key=True, serialize=False, editable=False, default=uuid.uuid4)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('certificate_number', models.CharField(max_length=40, unique=True)),
                ('issued_at', models.DateTimeField()),
                ('expires_at', models.DateTimeField(blank=True, null=True)),
                ('revoked_at', models.DateTimeField(blank=True, null=True)),
                ('revocation_reason', models.CharField(blank=True, max_length=180)),
                ('enrollment', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='certificate', to='training.trainingenrollment')),
            ],
            options={'ordering': ('-issued_at',)},
        ),
    ]
