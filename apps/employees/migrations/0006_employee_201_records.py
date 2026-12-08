# Generated for the staging Employee 201 feature foundation.
import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('employees', '0005_validate_employee_document_uploads'),
    ]

    operations = [
        migrations.CreateModel(
            name='EmployeeFamilyMember',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('full_name', models.CharField(max_length=180)),
                ('relationship', models.CharField(max_length=20, choices=[('SPOUSE', 'Spouse'), ('CHILD', 'Child'), ('PARENT', 'Parent'), ('SIBLING', 'Sibling'), ('OTHER', 'Other')])),
                ('date_of_birth', models.DateField(blank=True, null=True)),
                ('contact_number', models.CharField(max_length=30, blank=True)),
                ('is_dependent', models.BooleanField(default=False)),
                ('is_emergency_contact', models.BooleanField(default=False)),
                ('is_active', models.BooleanField(default=True)),
                ('employee', models.ForeignKey(to='employees.employee', on_delete=django.db.models.deletion.PROTECT, related_name='family_records')),
            ],
            options={'ordering': ('relationship', 'full_name')},
        ),
        migrations.CreateModel(
            name='EmployeeEducation',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('institution', models.CharField(max_length=180)),
                ('qualification', models.CharField(max_length=160)),
                ('field_of_study', models.CharField(max_length=160, blank=True)),
                ('start_date', models.DateField(blank=True, null=True)),
                ('end_date', models.DateField(blank=True, null=True)),
                ('honors', models.CharField(max_length=160, blank=True)),
                ('verification_status', models.CharField(max_length=20, choices=[('UNVERIFIED', 'Unverified'), ('PENDING', 'Pending'), ('VERIFIED', 'Verified'), ('REJECTED', 'Rejected')], default='UNVERIFIED')),
                ('is_active', models.BooleanField(default=True)),
                ('employee', models.ForeignKey(to='employees.employee', on_delete=django.db.models.deletion.PROTECT, related_name='education_records')),
            ],
            options={'ordering': ('-end_date', 'institution')},
        ),
        migrations.CreateModel(
            name='EmployeePreviousEmployment',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('employer', models.CharField(max_length=180)),
                ('position_title', models.CharField(max_length=160)),
                ('start_date', models.DateField(blank=True, null=True)),
                ('end_date', models.DateField(blank=True, null=True)),
                ('responsibilities', models.TextField(blank=True)),
                ('is_active', models.BooleanField(default=True)),
                ('employee', models.ForeignKey(to='employees.employee', on_delete=django.db.models.deletion.PROTECT, related_name='previous_employments')),
            ],
            options={'ordering': ('-end_date', 'employer')},
        ),
        migrations.CreateModel(
            name='EmployeeQualification',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('name', models.CharField(max_length=180)),
                ('issuing_organization', models.CharField(max_length=180, blank=True)),
                ('issue_date', models.DateField(blank=True, null=True)),
                ('expiry_date', models.DateField(blank=True, null=True)),
                ('verification_status', models.CharField(max_length=20, choices=[('UNVERIFIED', 'Unverified'), ('PENDING', 'Pending'), ('VERIFIED', 'Verified'), ('REJECTED', 'Rejected')], default='UNVERIFIED')),
                ('is_active', models.BooleanField(default=True)),
                ('employee', models.ForeignKey(to='employees.employee', on_delete=django.db.models.deletion.PROTECT, related_name='qualifications')),
            ],
            options={'ordering': ('expiry_date', 'name')},
        ),
        migrations.AddIndex(model_name='employeefamilymember', index=models.Index(fields=['employee', 'is_active'], name='emp201_family_emp_idx')),
        migrations.AddIndex(model_name='employeeeducation', index=models.Index(fields=['employee', 'is_active'], name='emp201_education_emp_idx')),
        migrations.AddIndex(model_name='employeepreviousemployment', index=models.Index(fields=['employee', 'is_active'], name='emp201_prior_emp_idx')),
        migrations.AddIndex(model_name='employeequalification', index=models.Index(fields=['employee', 'is_active'], name='emp201_qual_emp_idx')),
    ]
