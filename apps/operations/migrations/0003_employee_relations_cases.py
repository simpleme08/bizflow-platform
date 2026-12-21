import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('operations', '0002_private_policy_document_file'),
        ('employees', '0005_validate_employee_document_uploads'),
        ('organization', '0011_clock_controls'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='EmployeeRelationsCase',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('case_number', models.CharField(max_length=32)),
                ('category', models.CharField(choices=[('GRIEVANCE', 'Grievance'), ('DISCIPLINARY', 'Disciplinary'), ('HARASSMENT', 'Harassment'), ('SAFETY', 'Safety'), ('CONFLICT', 'Workplace conflict'), ('OTHER', 'Other')], max_length=16)),
                ('priority', models.CharField(choices=[('LOW', 'Low'), ('NORMAL', 'Normal'), ('HIGH', 'High'), ('URGENT', 'Urgent')], default='NORMAL', max_length=12)),
                ('status', models.CharField(choices=[('OPEN', 'Open'), ('UNDER_REVIEW', 'Under review'), ('RESOLVED', 'Resolved'), ('CLOSED', 'Closed')], default='OPEN', max_length=16)),
                ('summary', models.TextField()),
                ('opened_at', models.DateTimeField()),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('case_owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='owned_relations_cases', to=settings.AUTH_USER_MODEL)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relations_cases', to='employees.employee')),
                ('opened_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='opened_relations_cases', to=settings.AUTH_USER_MODEL)),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='employee_relations_cases', to='organization.organization')),
            ],
            options={'ordering': ('-opened_at',)},
        ),
        migrations.AddConstraint(
            model_name='employeerelationscase',
            constraint=models.UniqueConstraint(fields=('organization', 'case_number'), name='unique_relations_case_number_per_org'),
        ),
        migrations.CreateModel(
            name='EmployeeRelationsCaseAccess',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('access_level', models.CharField(choices=[('INVESTIGATOR', 'Investigator'), ('OBSERVER', 'Observer')], default='INVESTIGATOR', max_length=16)),
                ('case', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='access_grants', to='operations.employeerelationscase')),
                ('granted_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='granted_relations_case_access', to=settings.AUTH_USER_MODEL)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relations_case_access', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='employeerelationscaseaccess',
            constraint=models.UniqueConstraint(fields=('case', 'user'), name='unique_relations_case_user_access'),
        ),
        migrations.CreateModel(
            name='EmployeeRelationsCaseNote',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('body', models.TextField()),
                ('is_private', models.BooleanField(default=True)),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relations_case_notes', to=settings.AUTH_USER_MODEL)),
                ('case', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='notes', to='operations.employeerelationscase')),
            ],
        ),
    ]
