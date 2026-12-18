from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import include, path, reverse
from django.views.generic import TemplateView

from projects.models import Category, Project

# Только для проверки рендеринга согласуемого HTML-маршрута и reverse с префиксом.
center = TemplateView.as_view(template_name="notifications/center.html")
routes = [
    path("center/", center, name="center"),
    path("list", center, name="list"),
    path("<uuid:pk>/read", center, name="read"),
]
urlpatterns = [
    path("prefix/", include((routes, "notifications"))),
    path("", include("config.urls")),
]


class NotificationNavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(email="notify-ui@example.org")
        cls.project = Project.objects.create(
            author=cls.owner, category=Category.objects.create(name="Разработка"),
            title="Уведомления команды", description="Описание",
        )

    def test_guest_has_no_notification_entry_or_polling(self):
        for name in ("projects:catalog", "accounts:login"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertNotContains(response, "data-notifications")
                self.assertNotContains(response, "notifications.js")

    def test_authenticated_layouts_have_one_center(self):
        self.client.force_login(self.owner)
        for url in (
            reverse("projects:catalog"),
            reverse("projects:mine"),
            reverse("applications:mine"),
            reverse("profiles:detail", args=[self.owner.pk]),
            reverse("projects:team", args=[self.project.pk]),
            reverse("chat:thread", args=[self.project.pk]),
            reverse("tasks:board", args=[self.project.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "notifications.js", count=1)
                self.assertContains(response, "notifications.css", count=1)
                self.assertContains(response, "data-notifications", count=1)
                self.assertContains(response, 'id="nt-center"', count=1)
                self.assertContains(response, 'data-list-url="/notifications"')
                self.assertContains(response, 'data-read-url="/notifications/')
                self.assertNotContains(response, 'hx-get="/notifications')
                self.assertNotContains(response, 'data-csrf=""')
                self.assertIn("csrftoken", response.cookies)

    def test_workspace_fragments_do_not_duplicate_navigation(self):
        self.client.force_login(self.owner)
        for name in ("tasks:board", "chat:thread"):
            with self.subTest(name=name):
                response = self.client.get(
                    reverse(name, args=[self.project.pk]), headers={"HX-Request": "true"},
                )
                self.assertNotContains(response, "data-notifications")
                self.assertNotContains(response, "notifications.js")

    @override_settings(ROOT_URLCONF=__name__)
    def test_standalone_template_reuses_center_and_reversed_urls(self):
        self.client.force_login(self.owner)
        response = self.client.get("/prefix/center/")
        self.assertContains(response, 'id="nt-center"', count=1)
        self.assertContains(response, 'class="nt-list"', count=1)
        self.assertNotContains(response, "<dialog")
        self.assertContains(response, 'data-list-url="/prefix/list"')
        self.assertContains(
            response, 'data-read-url="/prefix/00000000-0000-0000-0000-000000000000/read"',
        )


    def test_real_center_requires_login_and_renders_one_panel(self):
        url = reverse("notifications:center")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
        self.client.force_login(self.owner)
        response = self.client.get(url)
        self.assertContains(response, 'id="nt-center"', count=1)
        self.assertContains(response, 'notifications.js', count=1)
        self.assertContains(response, 'class="pg-hero')
        self.assertNotContains(response, '<dialog')
        self.assertNotContains(response, 'Приглашение')
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.post(url).status_code, 405)
