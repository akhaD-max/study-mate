from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class NotificationMigrationMergeTests(TransactionTestCase):
    final = ("notifications", "0003_merge_supported_types")

    def migrate_to(self, name):
        executor = MigrationExecutor(connection)
        targets = [node for node in executor.loader.graph.leaf_nodes() if node[0] != "notifications"]
        targets.append(("notifications", name))
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_upgrade_from_both_branches(self):
        for branch in ("0002_alter_notification_type", "0002_limit_supported_types"):
            with self.subTest(branch=branch):
                try:
                    apps = self.migrate_to("0001_initial")
                    user = apps.get_model("accounts", "User").objects.create(
                        email=f"{uuid4()}@example.test",
                    )
                    category = apps.get_model("projects", "Category").objects.create(
                        name=str(uuid4()), slug=str(uuid4()),
                    )
                    project = apps.get_model("projects", "Project").objects.create(
                        author_id=user.pk, category_id=category.pk, title="Migration test",
                    )
                    model = apps.get_model("notifications", "Notification")
                    fields = {
                        "recipient_id": user.pk, "project_id": project.pk,
                        "target_id": uuid4(), "message": "Migration test",
                    }
                    supported = model.objects.create(type="task_assigned", **fields)
                    legacy = model.objects.create(type="invitation_received", **fields)
                    self.migrate_to(branch)
                    apps = self.migrate_to(self.final[1])
                    model = apps.get_model("notifications", "Notification")
                    self.assertTrue(model.objects.filter(pk=supported.pk).exists())
                    self.assertFalse(model.objects.filter(pk=legacy.pk).exists())
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        model.objects.create(type="invitation_received", **fields)
                finally:
                    self.migrate_to(self.final[1])
