from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('employees', '0005_validate_employee_document_uploads'),
    ]

    operations = [
        migrations.AddField(
            model_name='employeedocument',
            name='retention_hold',
            field=models.BooleanField(default=False),
        ),
    ]
