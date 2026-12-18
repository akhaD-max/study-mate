# ruff: noqa: RUF012
from django.db import migrations, models

SUPPORTED_TYPES = ["task_assigned", "application_submitted", "application_decided"]


def remove_unsupported_types(apps, schema_editor):
    Notification = apps.get_model("notifications", "Notification")
    Notification.objects.exclude(type__in=SUPPORTED_TYPES).delete()


class Migration(migrations.Migration):
    dependencies = [("notifications", "0001_initial")]

    operations = [
        migrations.RunPython(remove_unsupported_types, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="notification",
            name="notifications_notification_type_valid",
        ),
        migrations.AlterField(
            model_name="notification",
            name="type",
            field=models.CharField(
                choices=[
                    ("task_assigned", "Задача назначена"),
                    ("application_submitted", "Поступила заявка"),
                    ("application_decided", "Заявка рассмотрена"),
                ],
                max_length=32,
                verbose_name="тип",
            ),
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.CheckConstraint(
                condition=models.Q(type__in=SUPPORTED_TYPES),
                name="notifications_notification_type_valid",
            ),
        ),
    ]
