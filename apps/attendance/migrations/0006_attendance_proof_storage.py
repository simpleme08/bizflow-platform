import apps.attendance.storage
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('attendance', '0005_attendance_exception')]

    operations = [
        migrations.AlterField(
            model_name='attendancerecord',
            name='clock_in_photo',
            field=models.ImageField(blank=True, null=True, storage=apps.attendance.storage.AttendanceProofStorage(), upload_to='attendance/proofs/%Y/%m/%d/'),
        ),
        migrations.AlterField(
            model_name='attendancerecord',
            name='clock_out_photo',
            field=models.ImageField(blank=True, null=True, storage=apps.attendance.storage.AttendanceProofStorage(), upload_to='attendance/proofs/%Y/%m/%d/'),
        ),
    ]
