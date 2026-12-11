from django.db import IntegrityError, connection, transaction

from tasks.models import Task

from .base import TaskTestCase


class TaskModelTests(TaskTestCase):
    def test_title_and_status_constraints(self):
        for invalid in ({"title": ""}, {"status": "UNKNOWN"}):
            with self.subTest(invalid=invalid), self.assertRaises(IntegrityError), transaction.atomic():
                Task.objects.filter(pk=self.task.pk).update(**invalid)

    def test_deleting_membership_clears_assignment_and_preserves_task(self):
        self.membership.delete()
        self.task.refresh_from_db()
        self.assertIsNone(self.task.assignee_id)
        self.assertEqual(self.task.status, Task.Status.TODO)

    def test_deleting_project_cascades_to_tasks(self):
        self.project.delete()
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())

    def test_database_index_and_model_ordering(self):
        self.assertEqual(Task._meta.ordering, ("-created_at", "id"))
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, Task._meta.db_table)
        index = constraints["tasks_task_project_status_idx"]
        self.assertTrue(index["index"])
        self.assertEqual(index["columns"], ["project_id", "status"])
