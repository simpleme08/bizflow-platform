from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('leave', '0002_alter_leaveapplication_options_alter_leavetype_code_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='leavetype',
            name='unique_leave_type_code',
        ),
    ]
