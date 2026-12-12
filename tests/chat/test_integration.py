from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from chat.models import Message
from projects.models import Category, Project, ProjectMember, ProjectRole


class ChatIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(email="chat-lead@example.org", full_name="Руководитель")
        cls.member = users.create_user(email="chat-student@example.org")
        cls.project = Project.objects.create(
            author=cls.owner, category=Category.objects.create(name="Командная работа"),
            title="Интеграция чата", description="Учебный проект",
        )
        role = ProjectRole.objects.create(project=cls.project, name="Разработчик", capacity=1)
        ProjectMember.objects.create(project=cls.project, user=cls.member, role=role)

    def setUp(self):
        self.thread = reverse("chat:thread", args=[self.project.pk])
        self.send = reverse("chat:send", args=[self.project.pk])
        self.poll = reverse("chat:poll", args=[self.project.pk])
        self.team = reverse("projects:team", args=[self.project.pk])
        self.hx = {"HX-Request": "true"}
        self.client.force_login(self.owner)
        self.member_client = Client()
        self.member_client.force_login(self.member)

    def test_workspace_loads_chat_and_preserves_a_plain_link(self):
        response = self.client.get(self.team, {"tab": "chat"})
        self.assertContains(response, f'href="{self.thread}"')
        self.assertContains(response, f'hx-get="{self.thread}"')
        self.assertContains(response, 'id="chat-panel"', count=1)
        self.assertContains(response, "/static/css/chat.css")
        self.assertContains(response, "/static/js/chat.js")

    def test_first_message_reaches_an_already_open_empty_chat_once(self):
        opened = self.client.get(self.thread, headers=self.hx)
        self.assertContains(opened, "Пока нет сообщений. Напишите первым.")
        cursor = {
            "after_created": opened.context["poll_after_created"],
            "after_id": opened.context["poll_after_id"],
        }
        self.assertTrue(cursor["after_created"])
        sent = self.member_client.post(self.send, {"body": "Привет из второй сессии"}, headers=self.hx)
        self.assertContains(sent, "Привет из второй сессии")
        self.assertFalse(sent.context["form"].is_bound)
        polled = self.client.get(self.poll, cursor, headers=self.hx)
        self.assertContains(polled, "Привет из второй сессии", count=1)
        self.assertContains(polled, 'hx-swap-oob="beforeend:#chat-messages"')
        cursor = {
            "after_created": polled.context["poll_after_created"],
            "after_id": polled.context["poll_after_id"],
        }
        repeated = self.client.get(self.poll, cursor, headers=self.hx)
        self.assertEqual(repeated.context["chat_messages"], [])
        self.assertNotContains(repeated, 'class="ch-message ')
        self.assertContains(repeated, 'id="chat-poll"', count=1)

    def test_plain_send_and_relogin_keep_history_and_escape_user_text(self):
        body = '<script>alert("чат")</script>\nВторая строка'
        response = self.member_client.post(self.send, {"body": body})
        self.assertRedirects(response, self.thread)
        self.member_client.logout()
        self.member_client.force_login(self.member)
        history = self.member_client.get(self.thread)
        self.assertTemplateUsed(history, "chat/page.html")
        self.assertContains(history, "<!doctype html>")
        self.assertContains(history, "&lt;script&gt;")
        self.assertNotContains(history, '<script>alert("чат")</script>')
        self.assertContains(history, "chat-student</strong>")
        self.assertContains(history, 'class="ch-message ch-message-', count=1)
        self.assertNotContains(history, 'class="notice"')

    def test_own_messages_align_right_and_other_messages_align_left(self):
        self.member_client.post(self.send, {"body": "Сообщение участника"}, headers=self.hx)
        self.client.post(self.send, {"body": "Сообщение руководителя"}, headers=self.hx)
        member_message = Message.objects.get(body="Сообщение участника")
        owner_message = Message.objects.get(body="Сообщение руководителя")
        owner_view = self.client.get(self.thread, headers=self.hx)
        self.assertContains(
            owner_view,
            f'id="chat-message-{owner_message.pk}" class="ch-message ch-message-own"',
            count=1,
        )
        self.assertContains(
            owner_view,
            f'id="chat-message-{member_message.pk}" class="ch-message ch-message-other"',
            count=1,
        )
        member_view = self.member_client.get(self.thread, headers=self.hx)
        self.assertContains(
            member_view,
            f'id="chat-message-{member_message.pk}" class="ch-message ch-message-own"',
            count=1,
        )
        self.assertContains(
            member_view,
            f'id="chat-message-{owner_message.pk}" class="ch-message ch-message-other"',
            count=1,
        )

    def test_invalid_plain_send_returns_full_page_with_bound_form(self):
        for body in ("", " \t\n", "я" * 2001):
            with self.subTest(length=len(body)):
                response = self.client.post(self.send, {"body": body})
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "chat/page.html")
                self.assertContains(response, "<!doctype html>")
                self.assertContains(response, 'role="alert"')
                self.assertEqual(response.context["form"]["body"].value(), body)
        self.assertFalse(Message.objects.exists())

    def test_real_form_accepts_csrf_and_rejects_missing_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(self.send, {"body": "Без токена"}).status_code, 403)
        client.get(self.thread)
        response = client.post(self.send, {
            "body": "С токеном", "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        }, headers=self.hx)
        self.assertContains(response, "С токеном")
        self.assertEqual(Message.objects.count(), 1)

    def test_leaving_revokes_access_to_real_thread_and_poll_but_keeps_history(self):
        self.member_client.post(self.send, {"body": "До выхода"})
        leave = reverse("applications:leave", args=[self.project.pk])
        self.assertEqual(self.member_client.post(leave).status_code, 302)
        for url in (self.thread, self.poll):
            self.assertEqual(self.member_client.get(url, headers=self.hx).status_code, 404)
        self.assertEqual(self.member_client.post(self.send, {"body": "После выхода"}).status_code, 404)
        self.assertContains(self.client.get(self.thread), "До выхода")
        self.assertEqual(Message.objects.count(), 1)
