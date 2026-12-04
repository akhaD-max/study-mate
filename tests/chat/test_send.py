from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from chat import models
from chat.services import post_message

from .base import ChatTestCase


class ChatSendTests(ChatTestCase):
    def test_htmx_send_records_user_and_time_and_refreshes_panel(self):
        self.client.force_login(self.member)
        before_send = timezone.now()
        response = self.client.post(self.send_url, {"body": "  Привет, команда!  "}, headers=self.hx)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "chat/partials/chat_thread.html")
        message = models.Message.objects.get()
        self.assertEqual(message.author, self.member)
        self.assertEqual(message.project, self.project)
        self.assertEqual(message.body, "Привет, команда!")
        self.assertLessEqual(before_send, message.created_at)
        self.assertLessEqual(message.created_at, timezone.now())
        self.assertEqual(response.context["project"], self.project)
        self.assertEqual(response.context["chat_messages"], [message])
        self.assertEqual(response.context["last_created"], message.created_at.isoformat())
        self.assertEqual(response.context["last_id"], str(message.pk))
        self.assertFalse(response.context["form"].is_bound)

    def test_invalid_body_is_kept_in_bound_form(self):
        for body, error in (
            ("", "Сообщение не может быть пустым."),
            ("  \t\n ", "Сообщение не может быть пустым."),
            ("я" * 2001, "Сообщение длиннее 2000 символов."),
        ):
            for headers in ({}, self.hx):
                with self.subTest(body=repr(body[:30]), headers=headers):
                    response = self.client.post(self.send_url, {"body": body}, headers=headers)
                    self.assertEqual(response.status_code, 200)
                    self.assertTemplateUsed(response, "chat/partials/chat_thread.html")
                    form = response.context["form"]
                    self.assertTrue(form.is_bound)
                    self.assertEqual(form["body"].value(), body)
                    self.assertEqual(form.errors["body"], [error])
        self.assertFalse(models.Message.objects.exists())

    def test_plain_post_redirects_to_thread(self):
        response = self.client.post(self.send_url, {"body": "я" * 2000})
        self.assertRedirects(response, self.thread_url, fetch_redirect_response=False)
        self.assertEqual(len(models.Message.objects.get().body), 2000)

    def test_service_checks_permissions_and_body_independently(self):
        outsider = get_user_model().objects.create_user(email="chat-service-outsider@example.org")
        for user, project_id in (
            (AnonymousUser(), self.project.pk),
            (self.owner, uuid4()),
            (outsider, self.project.pk),
        ):
            with self.assertRaises(PermissionDenied):
                post_message(user=user, project_id=project_id, body="Привет")
        for body in (" \t ", "я" * 2001):
            with self.assertRaises(ValidationError):
                post_message(user=self.owner, project_id=self.project.pk, body=body)
        self.assertFalse(models.Message.objects.exists())
