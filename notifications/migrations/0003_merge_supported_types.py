# ruff: noqa: RUF012
from django.db import migrations


class Migration(migrations.Migration):
    # Both 0002 branches use the same choices. The main branch additionally
    # removes unsupported data and tightens the database constraint.
    dependencies = [
        ("notifications", "0002_alter_notification_type"),
        ("notifications", "0002_limit_supported_types"),
    ]
    operations = []
