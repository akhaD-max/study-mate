from django.test import Client
from django.urls import reverse

from tasks.models import Task

from .base import TaskTestCase


class TaskBoardUITests(TaskTestCase):
    def setUp(self):
        self.board = reverse("tasks:board", args=[self.project.pk])
        self.create = reverse("tasks:create", args=[self.project.pk])
        self.edit = reverse("tasks:edit", args=[self.project.pk, self.task.pk])
        self.status = reverse("tasks:status", args=[self.project.pk, self.task.pk])
        self.client.force_login(self.owner)
        self.hx = {"HX-Request": "true"}

    def test_tasks_tab_stays_in_workspace_and_loads_the_protected_board(self):
        for route in ("projects:detail", "projects:team"):
            with self.subTest(route=route):
                workspace_url = reverse(route, args=[self.project.pk])
                page = self.client.get(workspace_url, {"tab": "tasks"})
                self.assertEqual(page.context["active_tab"], "tasks")
                self.assertContains(page, f'id="pg-tab-tasks" href="{workspace_url}?tab=tasks"')
                self.assertContains(page, f'hx-get="{self.board}"', count=1)
                self.assertContains(page, 'id="pg-tab-chat"')
                self.assertNotContains(page, self.task.title)
        self.client.force_login(self.outsider)
        page = self.client.get(reverse("projects:detail", args=[self.project.pk]), {"tab": "tasks"})
        self.assertNotContains(page, self.board)
        self.assertEqual(self.client.get(self.board, headers=self.hx).status_code, 404)

    def test_drag_handle_is_limited_to_tasks_with_available_transitions(self):
        other_task = Task.objects.create(
            project=self.project,
            creator=self.owner,
            assignee=self.project.memberships.get(user=self.other_member),
            title="Задача другого участника",
        )
        self.client.force_login(self.member)
        page = self.client.get(self.board, headers=self.hx)
        self.assertContains(page, f'id="tk-task-{self.task.id}"')
        self.assertContains(page, f'id="tk-task-{other_task.id}"')
        self.assertContains(page, 'class="tk-drag-handle" draggable="true"', count=1)

    def test_create_and_edit_forms_swap_the_board_and_show_only_allowed_actions(self):
        initial = self.client.get(self.board, headers=self.hx)
        self.assertContains(initial, 'id="tasks-panel"', count=1)
        self.assertContains(initial, "Пока нет задач.", count=2)
        for status in Task.Status.values:
            self.assertContains(initial, f'data-drop-status="{status}"')
        self.assertContains(initial, 'class="tk-drag-handle" draggable="true"')
        self.assertContains(initial, 'id="id_title"', count=1)
        self.assertContains(initial, f'id="task-{self.task.id}-title"', count=1)
        self.assertContains(initial, f'hx-post="{self.edit}"')
        self.assertNotContains(initial, str(self.other_membership.pk))
        invalid = self.client.post(self.create, {"title": "Я", "description": "Сохранить текст"}, headers=self.hx)
        self.assertContains(invalid, "Название короче 3 символов.")
        self.assertContains(invalid, "Сохранить текст")
        self.assertContains(invalid, 'aria-labelledby="tk-dialog-title"\n            open')

        updated = self.client.post(self.edit, {
            "title": "<script>редактирование</script>", "assignee": self.membership.pk, "due_date": "2026-12-17",
        }, headers=self.hx)
        self.assertContains(updated, "&lt;script&gt;редактирование&lt;/script&gt;")
        self.assertContains(updated, 'datetime="2026-12-17"')
        self.assertContains(updated, 'name="status" value="IN_PROGRESS"')
        self.assertNotContains(updated, 'name="status" value="DONE"')

        self.client.force_login(self.member)
        moved = self.client.post(self.status, {"status": Task.Status.IN_PROGRESS}, headers=self.hx)
        self.assertContains(moved, 'name="status" value="DONE"')
        self.assertNotContains(moved, 'id="tk-open"')
        self.assertNotContains(moved, self.edit)

    def test_plain_board_and_create_work_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(self.create, {"title": "Эта задача не сохранится"}).status_code, 403)
        page = client.get(self.board, {"create": "1"})
        self.assertTemplateUsed(page, "tasks/page.html")
        self.assertContains(page, 'aria-labelledby="tk-dialog-title"\n            open')
        data = {"title": "Задача без JavaScript", "csrfmiddlewaretoken": client.cookies["csrftoken"].value}
        self.assertRedirects(client.post(self.create, data), self.board)
        self.assertTrue(Task.objects.filter(project=self.project, title=data["title"]).exists())
