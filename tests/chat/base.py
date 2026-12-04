from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from projects.models import Category, Project, ProjectMember, ProjectRole


@override_settings(TEMPLATES=[{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "OPTIONS": {"loaders": [("django.template.loaders.locmem.Loader", {
        "chat/page.html": "{% include 'chat/partials/chat_thread.html' %}",
        "chat/partials/chat_thread.html": "{{ form.body.errors }}{{ form.body }}",
        "chat/partials/chat_poll.html": "{{ poll_after_created }} {{ poll_after_id }}",
    })]},
}])
class ChatTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(email="chat-owner@example.org")
        cls.member = users.create_user(email="chat-member@example.org")
        cls.project = Project.objects.create(
            author=cls.owner, category=Category.objects.create(name="Разработка"),
            title="Учебный чат", description="Описание проекта",
        )
        cls.role = ProjectRole.objects.create(project=cls.project, name="Разработчик", capacity=2)
        ProjectMember.objects.create(project=cls.project, user=cls.member, role=cls.role)

    def setUp(self):
        self.hx = {"HX-Request": "true"}
        self.thread_url = reverse("chat:thread", args=[self.project.pk])
        self.send_url = reverse("chat:send", args=[self.project.pk])
        self.poll_url = reverse("chat:poll", args=[self.project.pk])
        self.client.force_login(self.owner)
