import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('talent', '0003_offboarding_clearance_evidence'),
        ('employees', '0005_validate_employee_document_uploads'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='BenefitDependent',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('full_name', models.CharField(max_length=180)),
                ('relationship', models.CharField(max_length=40)),
                ('birth_date', models.DateField(blank=True, null=True)),
                ('is_active', models.BooleanField(default=True)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='benefit_dependents', to='employees.employee')),
            ],
            options={'ordering': ('full_name',)},
        ),
        migrations.CreateModel(
            name='BenefitClaim',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('claim_type', models.CharField(max_length=80)),
                ('amount', models.DecimalField(decimal_places=2, max_digits=12)),
                ('description', models.TextField()),
                ('status', models.CharField(choices=[('PENDING', 'Pending review'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('PAID', 'Paid'), ('WITHDRAWN', 'Withdrawn')], default='PENDING', max_length=12)),
                ('decision_note', models.TextField(blank=True)),
                ('submitted_at', models.DateTimeField()),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('paid_at', models.DateTimeField(blank=True, null=True)),
                ('payment_reference', models.CharField(blank=True, max_length=120)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='benefit_claims', to='employees.employee')),
                ('enrollment', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='claims', to='talent.benefitenrollment')),
                ('reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='reviewed_benefit_claims', to=settings.AUTH_USER_MODEL)),
                ('submitted_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='submitted_benefit_claims', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ('-submitted_at',)},
        ),
        migrations.AddConstraint(
            model_name='benefitclaim',
            constraint=models.CheckConstraint(condition=models.Q(('amount__gt', 0)), name='benefit_claim_amount_positive'),
        ),
        migrations.CreateModel(
            name='PerformanceFeedback',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('relationship', models.CharField(choices=[('SELF', 'Self'), ('MANAGER', 'Manager'), ('PEER', 'Peer'), ('DIRECT_REPORT', 'Direct report')], max_length=16)),
                ('rating', models.PositiveSmallIntegerField()),
                ('strengths', models.TextField(blank=True)),
                ('development_areas', models.TextField(blank=True)),
                ('comments', models.TextField(blank=True)),
                ('submitted_at', models.DateTimeField()),
                ('review', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='feedback_entries', to='talent.performancereview')),
                ('reviewer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='performance_feedback_given', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='performancefeedback',
            constraint=models.UniqueConstraint(fields=('review', 'reviewer'), name='unique_review_feedback_reviewer'),
        ),
        migrations.AddConstraint(
            model_name='performancefeedback',
            constraint=models.CheckConstraint(condition=models.Q(('rating__gte', 1), ('rating__lte', 5)), name='performance_feedback_rating_range'),
        ),
        migrations.CreateModel(
            name='PerformanceImprovementPlan',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('title', models.CharField(max_length=180)),
                ('objectives', models.TextField()),
                ('start_date', models.DateField()),
                ('end_date', models.DateField()),
                ('status', models.CharField(choices=[('DRAFT', 'Draft'), ('ACTIVE', 'Active'), ('COMPLETED', 'Completed'), ('CANCELLED', 'Cancelled')], default='DRAFT', max_length=12)),
                ('cycle', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='improvement_plans', to='talent.performancecycle')),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='improvement_plans', to='employees.employee')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='owned_improvement_plans', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ('-start_date',)},
        ),
        migrations.CreateModel(
            name='PerformancePlanCheckIn',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('check_in_date', models.DateField()),
                ('progress', models.PositiveSmallIntegerField()),
                ('notes', models.TextField()),
                ('plan', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='check_ins', to='talent.performanceimprovementplan')),
                ('reviewer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='performance_plan_check_ins', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ('-check_in_date',)},
        ),
        migrations.AddConstraint(
            model_name='performanceplancheckin',
            constraint=models.CheckConstraint(condition=models.Q(('progress__lte', 100)), name='performance_plan_progress_range'),
        ),
    ]
