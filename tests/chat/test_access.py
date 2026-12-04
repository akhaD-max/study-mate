from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from applications.models import Application
from chat import models

from .base import ChatTestCase


class ChatAccessTests(ChatTestCase):
    def test_owner_and_member_can_open_send_and_poll(self):
        for user in (self.owner, self.member):
            with self.subTest(user=user):
                self.client.force_login(user)
                page = self.client.get(self.thread_url)
                self.assertEqual(page.status_code, 200)
                self.assertTemplateUsed(page, "chat/page.html")
                thread = self.client.get(self.thread_url, headers=self.hx)
                self.assertEqual(thread.status_code, 200)
                self.assertTemplateUsed(thread, "chat/partials/chat_thread.html")
                self.assertTemplateNotUsed(thread, "chat/page.html")
                sent = self.client.post(self.send_url, {"body": "Всем привет"}, headers=self.hx)
                self.assertEqual(sent.status_code, 200)
                poll = self.client.get(self.poll_url, headers=self.hx)
                self.assertEqual(poll.status_code, 200)
                for response in (page, thread, sent, poll):
                    self.assertIn("no-store", response.headers["Cache-Control"])
                for response in (page, thread, poll):
                    self.assertIn("HX-Request", response.headers["Vary"])

    def test_pending_candidate_and_outsider_cannot_access_chat(self):
        users = get_user_model().objects
        candidate = users.create_user(email="chat-candidate@example.org")
        outsider = users.create_user(email="chat-outsider@example.org")
        Application.objects.create(user=candidate, project=self.project, role=self.role)
        for user in (candidate, outsider):
            with self.subTest(user=user):
                self.client.force_login(user)
                self.assert_all_endpoints_return(404)
        self.assertFalse(models.Message.objects.exists())

    def test_leaving_revokes_access_but_keeps_messages(self):
        self.client.force_login(self.member)
        self.assertEqual(
            self.client.post(self.send_url, {"body": "До выхода"}, headers=self.hx).status_code,
            200,
        )
        leave = reverse("applications:leave", args=[self.project.pk])
        self.assertEqual(self.client.post(leave).status_code, 302)
        self.assert_all_endpoints_return(404)
        self.assertEqual(models.Message.objects.get().author, self.member)

    def test_missing_project_returns_404(self):
        project_id = uuid4()
        self.thread_url = reverse("chat:thread", args=[project_id])
        self.send_url = reverse("chat:send", args=[project_id])
        self.poll_url = reverse("chat:poll", args=[project_id])
        self.assert_all_endpoints_return(404)

    def test_empty_thread_starts_with_blank_form_and_cursor(self):
        response = self.client.get(self.thread_url, headers=self.hx)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["chat_messages"], [])
        self.assertEqual(response.context["last_created"], "")
        self.assertEqual(response.context["last_id"], "")
        self.assertFalse(response.context["form"].is_bound)

    def test_anonymous_redirects_to_login_with_next(self):
        self.client.logout()
        login = reverse("accounts:login")
        for url, response in self.chat_responses():
            self.assertRedirects(response, f"{login}?next={url}", fetch_redirect_response=False)

    def test_http_methods(self):
        self.assertEqual(self.client.post(self.thread_url).status_code, 405)
        self.assertEqual(self.client.get(self.send_url).status_code, 405)
        self.assertEqual(self.client.post(self.poll_url).status_code, 405)

    def test_send_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(self.send_url, {"body": "Привет"}).status_code, 403)
        self.assertFalse(models.Message.objects.exists())

    def chat_responses(self):
        return (
            (self.thread_url, self.client.get(self.thread_url, headers=self.hx)),
            (self.send_url, self.client.post(self.send_url, {"body": "Привет"}, headers=self.hx)),
            (self.poll_url, self.client.get(self.poll_url, headers=self.hx)),
        )

    def assert_all_endpoints_return(self, status_code):
        for url, response in self.chat_responses():
            self.assertEqual(response.status_code, status_code, url)
