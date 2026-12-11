from django.test import override_settings
from django.urls import reverse

from tasks.models import Task

from .base import TaskTestCase


@override_settings(TEMPLATES=[{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "OPTIONS": {"loaders": [("django.template.loaders.locmem.Loader", {
        "tasks/page.html": "{% include 'tasks/partials/board.html' %}",
        "tasks/partials/board.html": (
            '<section id="tasks-panel">'
            '{% if alert %}<p role="alert">{{ alert }}</p>{% endif %}'
            '{{ create_form.title.errors }}{{ create_form.title }}'
            '{{ create_form.description }}'
            '{% for status, label, tasks in columns %}{% for task in tasks %}'
            '{{ task.edit_form.title.errors }}{{ task.edit_form.title }}'
            '{{ task.edit_form.description }}'
            '{% endfor %}{% endfor %}</section>'
        ),
    })]},
}])
class TaskHTTPTestCase(TaskTestCase):
    def setUp(self):
        self.board_url = reverse("tasks:board", args=[self.project.pk])
        self.create_url = reverse("tasks:create", args=[self.project.pk])
        self.edit_url = reverse("tasks:edit", args=[self.project.pk, self.task.pk])
        self.status_url = reverse("tasks:status", args=[self.project.pk, self.task.pk])
        self.client.force_login(self.owner)
        self.hx = {"HX-Request": "true"}


class TaskViewTests(TaskHTTPTestCase):
    def test_board_templates_and_context(self):
        page = self.client.get(self.board_url)
        self.assertTemplateUsed(page, "tasks/page.html")
        partial = self.client.get(self.board_url, headers=self.hx)
        self.assertTemplateUsed(partial, "tasks/partials/board.html")
        self.assertTemplateNotUsed(partial, "tasks/page.html")
        self.assertIn("HX-Request", partial.headers["Vary"])
        self.assertIn("no-store", partial.headers["Cache-Control"])
        columns = partial.context["columns"]
        self.assertEqual([status for status, _, _ in columns], Task.Status.values)
        self.assertEqual(columns[1][2], [])
        task = columns[0][2][0]
        self.assertEqual(task, self.task)
        self.assertEqual(task.allowed_transitions, [("IN_PROGRESS", "В работу")])
        self.assertIn('type="date"', str(task.edit_form["due_date"]))

    def test_create_edit_and_status_without_javascript(self):
        result = self.client.post(self.create_url, {"title": "Созданная задача"})
        self.assertRedirects(result, self.board_url, fetch_redirect_response=False)
        result = self.client.post(self.edit_url, {
            "title": "Изменённая задача", "assignee": self.membership.pk, "due_date": "2026-12-17",
        })
        self.assertRedirects(result, self.board_url, fetch_redirect_response=False)
        result = self.client.post(self.status_url, {"status": "IN_PROGRESS"})
        self.assertRedirects(result, self.board_url, fetch_redirect_response=False)
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Изменённая задача")
        self.assertEqual(self.task.status, Task.Status.IN_PROGRESS)
        form = self.client.get(self.board_url).context["columns"][1][2][0].edit_form
        self.assertIn('value="2026-12-17"', str(form["due_date"]))

    def test_htmx_success_returns_updated_board_with_blank_form(self):
        response = self.client.post(self.create_url, {"title": "Новая задача"}, headers=self.hx)
        self.assertTemplateUsed(response, "tasks/partials/board.html")
        self.assertTemplateNotUsed(response, "tasks/page.html")
        self.assertFalse(response.context["create_form"].is_bound)
        self.assertEqual(len(response.context["columns"][0][2]), 2)

    def test_invalid_create_and_edit_keep_submitted_values_in_target_form(self):
        data = {"title": "Я", "description": "Сохранённое описание"}
        page = self.client.post(self.create_url, data)
        self.assertTemplateUsed(page, "tasks/page.html")
        self.assertContains(page, "Название короче 3 символов.", count=1)
        self.assertContains(page, data["description"])
        partial = self.client.post(self.edit_url, data, headers=self.hx)
        self.assertTemplateNotUsed(partial, "tasks/page.html")
        self.assertContains(partial, "Название короче 3 символов.", count=1)
        self.assertContains(partial, data["description"])
        self.assertFalse(partial.context["create_form"].is_bound)
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Первая задача")

    def test_invalid_status_returns_board_alert(self):
        for headers in ({}, self.hx):
            with self.subTest(headers=headers):
                result = self.client.post(self.status_url, {"status": "DONE"}, headers=headers)
                self.assertContains(result, "Такой переход недопустим.")
                self.assertContains(result, 'role="alert"')
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, Task.Status.TODO)
