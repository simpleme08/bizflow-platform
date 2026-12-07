from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('talent', '0004_ats_interview_offer_probation')]
    operations = [
        migrations.AddConstraint(
            model_name='interviewschedule',
            constraint=models.CheckConstraint(condition=models.Q(('score__isnull', True), models.Q(('score__gte', 1), ('score__lte', 5)), _connector='OR'), name='interview_score_range'),
        ),
        migrations.AddConstraint(
            model_name='offerapproval',
            constraint=models.CheckConstraint(condition=models.Q(('proposed_salary__gt', 0)), name='candidate_offer_salary_positive'),
        ),
    ]
