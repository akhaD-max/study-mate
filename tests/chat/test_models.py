import uuid
from datetime import UTC, datetime

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, connection, transaction
from django.test import TestCase
from django.urls import reverse

from chat.admin import MessageAdmin
from chat.models import Message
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


class MessageModelTests(TestCase):
    def setUp(self):
        self.author = make_user("author@example.com")
        self.member = make_user("member@example.com")
        self.category = Category.objects.create(
            name="Разработка",
            slug="development",
        )
        self.project = Project.objects.create(
            author=self.author,
            category=self.category,
            title="Платформа StudyMate",
            description="Рабочее пространство команды.",
        )

    def test_message_schema_metadata_and_related_names(self):
        self.assertEqual(Message._meta.verbose_name, "сообщение чата")
        self.assertEqual(Message._meta.verbose_name_plural, "сообщения чата")
        self.assertEqual(Message._meta.ordering, ("created_at", "id"))

        fields = {field.name: field for field in Message._meta.concrete_fields}
        self.assertEqual(
            set(fields.keys()),
            {"id", "project", "author", "body", "created_at"},
        )
        self.assertEqual(fields["project"].remote_field.related_name, "messages")
        self.assertEqual(fields["author"].remote_field.related_name, "chat_messages")
        self.assertFalse(fields["id"].editable)
        self.assertEqual(fields["body"].max_length, 2000)

        for field_name in ("project", "author", "body", "created_at"):
            self.assertRegex(str(fields[field_name].verbose_name), r"[а-яА-ЯёЁ]")

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE tablename = %s AND indexname = %s
                """,
                [Message._meta.db_table, "chat_msg_project_created_idx"],
            )
            row = cursor.fetchone()
        self.assertIsNotNone(row)

    def test_create_message_and_reverse_relations(self):
        message = Message.objects.create(
            project=self.project,
            author=self.member,
            body="Привет, команда!",
        )

        self.assertIsInstance(message.pk, uuid.UUID)
        self.assertIsNotNone(message.created_at)
        self.assertEqual(list(self.project.messages.all()), [message])
        self.assertEqual(list(self.member.chat_messages.all()), [message])

    def test_body_non_empty_and_max_length_2000_in_postgresql(self):
        exact = Message.objects.create(
            project=self.project,
            author=self.author,
            body="а" * 2000,
        )
        self.assertEqual(len(exact.body), 2000)

        empty = Message(project=self.project, author=self.author, body="")
        with self.assertRaises(ValidationError):
            empty.full_clean()

        with self.assertRaises(IntegrityError), transaction.atomic():
            Message.objects.create(
                project=self.project,
                author=self.author,
                body="",
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Message.objects.filter(pk=exact.pk).update(body="")

        too_long = Message(
            project=self.project,
            author=self.author,
            body="б" * 2001,
        )
        with self.assertRaises(ValidationError):
            too_long.full_clean()

        with self.assertRaises(DataError), transaction.atomic():
            Message.objects.create(
                project=self.project,
                author=self.author,
                body="б" * 2001,
            )

    def test_default_ordering_by_created_at_and_id(self):
        smaller_id = uuid.UUID("00000000-0000-4000-8000-000000000001")
        larger_id = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
        same_time = datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC)

        second = Message.objects.create(
            id=larger_id,
            project=self.project,
            author=self.author,
            body="Второе при равном времени",
        )
        first = Message.objects.create(
            id=smaller_id,
            project=self.project,
            author=self.member,
            body="Первое при равном времени",
        )
        Message.objects.filter(pk__in=[first.pk, second.pk]).update(
            created_at=same_time
        )

        self.assertEqual(
            list(self.project.messages.values_list("id", flat=True)),
            [smaller_id, larger_id],
        )

    def test_cascade_delete_on_author_and_project(self):
        author_msg = Message.objects.create(
            project=self.project,
            author=self.author,
            body="Сообщение автора",
        )
        member_msg = Message.objects.create(
            project=self.project,
            author=self.member,
            body="Сообщение участника",
        )

        self.member.delete()
        self.assertFalse(Message.objects.filter(pk=member_msg.pk).exists())
        self.assertTrue(Message.objects.filter(pk=author_msg.pk).exists())

        self.project.delete()
        self.assertEqual(Message.objects.count(), 0)


class MessageAdminTests(TestCase):
    def setUp(self):
        self.superuser = make_user("admin@example.com", superuser=True)
        self.client.force_login(self.superuser)
        self.category = Category.objects.create(name="Дизайн", slug="design")
        self.project = Project.objects.create(
            author=self.superuser,
            category=self.category,
            title="Дизайн-система",
        )

    def test_message_registered_in_admin_with_expected_configuration(self):
        self.assertIn(Message, admin.site._registry)
        model_admin = admin.site._registry[Message]
        self.assertIsInstance(model_admin, MessageAdmin)
        self.assertEqual(model_admin.list_display, ("project", "author", "created_at"))
        self.assertEqual(model_admin.list_filter, ("created_at",))
        self.assertEqual(model_admin.search_fields, ("body",))
        self.assertEqual(model_admin.readonly_fields, ("created_at",))

        message = Message.objects.create(
            project=self.project,
            author=self.superuser,
            body="Проверка админки",
        )
        self.assertEqual(
            self.client.get(reverse("admin:chat_message_changelist")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("admin:chat_message_add")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse("admin:chat_message_change", args=[message.pk])
            ).status_code,
            200,
        )
