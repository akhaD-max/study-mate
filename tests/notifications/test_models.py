import uuid
from datetime import timedelta

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, connection, models, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification
from projects.models import Category, Project

User = get_user_model()

PASSWORD = "test-pass-12345"


def make_user(email: str, password: str = PASSWORD, *, superuser: bool = False):
    kwargs = {"email": email, "password": password}
    if User.USERNAME_FIELD != "email":
        kwargs[User.USERNAME_FIELD] = email
    if superuser:
        return User.objects.create_superuser(**kwargs)
    return User.objects.create_user(**kwargs)


class NotificationModelTests(TestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.recipient = make_user("recipient@example.com")
        self.category = Category.objects.create(
            name="Разработка",
            slug="development",
        )
        self.project = Project.objects.create(
            author=self.author,
            category=self.category,
            title="Учебный календарь",
            description="Описание проекта.",
        )

    def _make(self, **kwargs):
        defaults = {
            "recipient": self.recipient,
            "type": Notification.Type.TASK_ASSIGNED,
            "project": self.project,
            "target_id": uuid.uuid4(),
            "message": "Вам назначена задача.",
        }
        defaults.update(kwargs)
        return Notification.objects.create(**defaults)

    def test_create_notification_saves_fields_and_null_read_at(self):
        notification = self._make()

        self.assertIsInstance(notification.pk, uuid.UUID)
        self.assertEqual(notification.recipient, self.recipient)
        self.assertEqual(notification.project, self.project)
        self.assertEqual(notification.type, Notification.Type.TASK_ASSIGNED)
        self.assertEqual(notification.get_type_display(), "Задача назначена")
        self.assertEqual(notification.message, "Вам назначена задача.")
        self.assertIsNotNone(notification.created_at)
        self.assertIsNone(notification.read_at)

        stored = Notification.objects.get(pk=notification.pk)
        self.assertIsNone(stored.read_at)

        # Явный null сохраняется, отметка о чтении выходит из выборки непрочитанных.
        explicit_null = self._make(read_at=None)
        self.assertIsNone(explicit_null.read_at)
        self.assertEqual(Notification.objects.filter(read_at__isnull=True).count(), 2)

        stored.read_at = timezone.now()
        stored.save()
        self.assertEqual(Notification.objects.filter(read_at__isnull=True).count(), 1)

    def test_type_choices_match_contract_matrix(self):
        self.assertEqual(
            Notification.Type.choices,
            [
                ("task_assigned", "Задача назначена"),
                ("application_submitted", "Поступила заявка"),
                ("invitation_received", "Приглашение получено"),
                ("application_decided", "Заявка рассмотрена"),
            ],
        )
        self.assertEqual(Notification._meta.get_field("type").max_length, 32)

    def test_relations_use_related_names_and_target_is_plain_uuid(self):
        notification = self._make()

        self.assertEqual(notification.recipient_id, self.recipient.pk)
        self.assertEqual(notification.project_id, self.project.pk)
        self.assertIn(notification, self.recipient.received_notifications.all())
        self.assertIn(notification, self.project.notifications.all())

        recipient_field = Notification._meta.get_field("recipient")
        project_field = Notification._meta.get_field("project")
        target_field = Notification._meta.get_field("target_id")

        self.assertFalse(target_field.is_relation)
        self.assertEqual(recipient_field.related_query_name(), "received_notifications")
        self.assertEqual(project_field.related_query_name(), "notifications")
        self.assertIs(recipient_field.remote_field.on_delete, models.CASCADE)
        self.assertIs(project_field.remote_field.on_delete, models.CASCADE)

    def test_ordering_by_created_at_desc_then_id_desc(self):
        first = self._make()
        second = self._make()
        third = self._make()

        self.assertEqual(Notification._meta.ordering, ["-created_at", "-id"])

        # При равном времени записи идут в порядке убывания UUID.
        same_moment = timezone.now()
        for pk in (first.pk, second.pk, third.pk):
            Notification.objects.filter(pk=pk).update(created_at=same_moment)

        ordered = list(Notification.objects.all())
        expected_ids = sorted([first.pk, second.pk, third.pk], reverse=True)
        self.assertEqual([item.pk for item in ordered], expected_ids)

        # Более позднее время важнее идентификатора.
        newest = self._make()
        Notification.objects.filter(pk=newest.pk).update(
            created_at=same_moment + timedelta(seconds=1)
        )
        ordered = list(Notification.objects.all())
        self.assertEqual(ordered[0].pk, newest.pk)
        self.assertEqual([item.pk for item in ordered[1:]], expected_ids)

    def test_check_constraints_reject_empty_message_and_unknown_type(self):
        notification = self._make()

        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.filter(pk=notification.pk).update(message="")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.filter(pk=notification.pk).update(type="unknown_type")

        # Отсутствие сообщения тоже нарушает ограничение непустоты.
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                recipient=self.recipient,
                type=Notification.Type.TASK_ASSIGNED,
                project=self.project,
                target_id=uuid.uuid4(),
            )

    def test_message_length_255_validated_and_enforced_by_postgres(self):
        exact = self._make(message="а" * 255)
        self.assertEqual(len(exact.message), 255)

        too_long = Notification(
            recipient=self.recipient,
            type=Notification.Type.TASK_ASSIGNED,
            project=self.project,
            target_id=uuid.uuid4(),
            message="б" * 256,
        )
        with self.assertRaises(ValidationError):
            too_long.full_clean()

        with self.assertRaises(DataError), transaction.atomic():
            Notification.objects.create(
                recipient=self.recipient,
                type=Notification.Type.TASK_ASSIGNED,
                project=self.project,
                target_id=uuid.uuid4(),
                message="б" * 256,
            )

    def test_repeated_recipient_type_target_stored_as_separate_events(self):
        target = uuid.uuid4()
        first = self._make(target_id=target)
        second = self._make(target_id=target)

        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.recipient,
                type=Notification.Type.TASK_ASSIGNED,
                target_id=target,
            ).count(),
            2,
        )

    def test_database_constraints_and_indexes(self):
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(
                cursor, Notification._meta.db_table
            )
            cursor.execute(
                "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = %s",
                [Notification._meta.db_table],
            )
            indexes = dict(cursor.fetchall())

        self.assertIn("notifications_notification_message_non_empty", constraints)
        self.assertIn("notifications_notification_type_valid", constraints)

        # Уникальность (recipient, type, target_id) не создана: повторы разрешены.
        self.assertFalse(
            any(
                details.get("unique")
                and set(details["columns"]) == {"recipient_id", "type", "target_id"}
                for details in constraints.values()
            )
        )

        created_index = indexes["notif_recipient_created_idx"]
        self.assertIn("recipient_id", created_index)
        self.assertIn("created_at DESC", created_index)
        self.assertIn("id DESC", created_index)

        unread_index = indexes["notif_recipient_unread_idx"]
        self.assertIn("WHERE", unread_index)
        self.assertIn("read_at IS NULL", unread_index)

    def test_deleting_recipient_cascades_their_notifications_only(self):
        mine = self._make()
        others = self._make(recipient=self.author)

        self.recipient.delete()

        self.assertFalse(Notification.objects.filter(pk=mine.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=others.pk).exists())
        self.project.refresh_from_db()

    def test_deleting_project_cascades_its_notifications_only(self):
        mine = self._make()
        other_project = Project.objects.create(
            author=self.author,
            category=self.category,
            title="Другой проект",
            description="Описание проекта.",
        )
        other_note = self._make(project=other_project)

        self.project.delete()

        self.assertFalse(Notification.objects.filter(pk=mine.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=other_note.pk).exists())
        self.recipient.refresh_from_db()


class NotificationAdminTests(TestCase):
    def setUp(self):
        self.superuser = make_user("admin@example.com", superuser=True)

    def test_notification_registered_minimally_in_admin(self):
        self.assertIn(Notification, admin.site._registry)
        model_admin = admin.site._registry[Notification]
        self.assertEqual(model_admin.actions, ())

        self.client.force_login(self.superuser)
        response = self.client.get(
            reverse("admin:notifications_notification_changelist")
        )
        self.assertEqual(response.status_code, 200)
