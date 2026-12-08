import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('operations', '0003_employee_relations_cases'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='EmployeeRelationsIntake',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('category', models.CharField(choices=[('GRIEVANCE', 'Grievance'), ('DISCIPLINARY', 'Disciplinary'), ('HARASSMENT', 'Harassment'), ('SAFETY', 'Safety'), ('CONFLICT', 'Workplace conflict'), ('OTHER', 'Other')], max_length=16)),
                ('priority', models.CharField(choices=[('LOW', 'Low'), ('NORMAL', 'Normal'), ('HIGH', 'High'), ('URGENT', 'Urgent')], default='NORMAL', max_length=12)),
                ('summary', models.TextField()),
                ('status', models.CharField(choices=[('NEW', 'New'), ('ACKNOWLEDGED', 'Acknowledged'), ('CONVERTED', 'Converted to case'), ('CLOSED', 'Closed')], default='NEW', max_length=16)),
                ('submitted_at', models.DateTimeField()),
                ('acknowledged_at', models.DateTimeField(blank=True, null=True)),
                ('acknowledged_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='acknowledged_relations_intakes', to=settings.AUTH_USER_MODEL)),
                ('converted_case', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='source_intake', to='operations.employeerelationscase')),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relations_intakes', to='employees.employee')),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='employee_relations_intakes', to='organization.organization')),
            ],
            options={'ordering': ('-submitted_at',)},
        ),
    ]
