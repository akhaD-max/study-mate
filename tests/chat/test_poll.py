from datetime import timedelta
from uuid import UUID

from django.utils import timezone

from chat import models
from chat.selectors import messages_after
from projects.models import Project

from .base import ChatTestCase


class ChatPollTests(ChatTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.timestamp = timezone.now().replace(microsecond=123456)
        other_project = Project.objects.create(
            author=cls.owner, category=cls.project.category,
            title="Другой чат", description="Другой проект",
        )
        models.Message.objects.bulk_create([
            models.Message(id=UUID(int=i), project=cls.project, author=cls.owner, body=f"Сообщение {i}")
            for i in reversed(range(1, 104))
        ])
        models.Message.objects.filter(project=cls.project).update(created_at=cls.timestamp)
        models.Message.objects.filter(pk=UUID(int=103)).update(created_at=cls.timestamp + timedelta(seconds=1))
        other_message = models.Message.objects.create(project=other_project, author=cls.owner, body="Другой чат")
        models.Message.objects.filter(pk=other_message.pk).update(created_at=cls.timestamp + timedelta(seconds=2))

    def test_thread_returns_latest_50_in_ascending_order(self):
        response = self.client.get(self.thread_url, headers=self.hx)
        self.assertEqual(response.status_code, 200)
        messages = response.context["chat_messages"]
        self.assertEqual([message.pk.int for message in messages], list(range(54, 104)))
        self.assertEqual(response.context["last_created"], messages[-1].created_at.isoformat())
        self.assertEqual(response.context["last_id"], str(messages[-1].pk))

    def test_poll_limits_batch_and_advances_by_time_and_uuid(self):
        response = self.poll_from(self.timestamp, UUID(int=1))
        self.assertEqual([m.pk.int for m in response.context["chat_messages"]], list(range(2, 102)))
        self.assertEqual(response.context["poll_after_created"], self.timestamp.isoformat())
        self.assertEqual(response.context["poll_after_id"], str(UUID(int=101)))
        response = self.poll_from(self.timestamp, UUID(int=101))
        messages = response.context["chat_messages"]
        self.assertEqual([m.pk.int for m in messages], [102, 103])
        self.assertEqual(response.context["poll_after_created"], messages[-1].created_at.isoformat())
        self.assertEqual(response.context["poll_after_id"], str(UUID(int=103)))
        response = self.poll_from(messages[-1].created_at, messages[-1].pk)
        self.assertEqual(response.context["chat_messages"], [])
        self.assertEqual(response.context["poll_after_created"], messages[-1].created_at.isoformat())
        self.assertEqual(response.context["poll_after_id"], str(messages[-1].pk))

    def test_poll_empty_partial_and_malformed_cursor(self):
        for after_created, after_id in (
            ("", ""),
            (self.timestamp.isoformat(), ""),
            ("", str(UUID(int=1))),
            ("2026-02-31T12:00:00Z", str(UUID(int=1))),
            (self.timestamp.isoformat(), "не UUID"),
            (self.timestamp.replace(tzinfo=None).isoformat(), str(UUID(int=1))),
        ):
            with self.subTest(after_created=after_created, after_id=after_id):
                response = self.client.get(self.poll_url, {
                    "after_created": after_created,
                    "after_id": after_id,
                })
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "chat/partials/chat_poll.html")
                self.assertEqual(response.context["chat_messages"], [])
                self.assertEqual(response.context["poll_after_created"], after_created)
                self.assertEqual(response.context["poll_after_id"], after_id)

    def test_selector_honors_custom_limit_and_prefetches_author_in_same_query(self):
        with self.assertNumQueries(1):
            messages = messages_after(self.project.pk, self.timestamp, UUID(int=1), limit=2)
            self.assertEqual([m.pk.int for m in messages], [2, 3])
            self.assertEqual([m.author for m in messages], [self.owner, self.owner])

    def poll_from(self, created_at, message_id):
        response = self.client.get(self.poll_url, {
            "after_created": created_at.isoformat(),
            "after_id": str(message_id),
        }, headers=self.hx)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "chat/partials/chat_poll.html")
        self.assertEqual(response.context["project"], self.project)
        return response
