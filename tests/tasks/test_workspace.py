from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from projects.models import Category, Project, ProjectMember, ProjectRole
from tasks.models import Task


class TaskWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(email="owner@tasks.test", full_name="Руководитель")
        cls.member = users.create_user(email="member@tasks.test", full_name="Участник")
        cls.other = users.create_user(email="other@tasks.test", full_name="Другой")
        cls.outsider = users.create_user(email="outsider@tasks.test")
        category = Category.objects.create(name="Задачи")
        cls.project = Project.objects.create(author=cls.owner, category=category, title="Проект")
        role = ProjectRole.objects.create(project=cls.project, name="Роль", capacity=3)
        cls.membership = ProjectMember.objects.create(project=cls.project, role=role, user=cls.member)
        ProjectMember.objects.create(project=cls.project, role=role, user=cls.other)
        other_project = Project.objects.create(author=cls.owner, category=category, title="Другой проект")
        other_role = ProjectRole.objects.create(project=other_project, name="Роль", capacity=1)
        cls.foreign_member = ProjectMember.objects.create(project=other_project, role=other_role, user=cls.outsider)
        cls.task = Task.objects.create(project=cls.project, creator=cls.owner, title="Первая задача", assignee=cls.membership)

    def test_board_and_creation(self):
        self.client.force_login(self.owner)
        board = self.client.get(reverse("projects:team", args=[self.project.pk]), {"tab": "tasks"})
        for text in ("О проекте", "Участники", "Чат", "Задачи", "К выполнению", "В работе", "Готово", "Первая задача"):
            self.assertContains(board, text)
        url = reverse("tasks:create", args=[self.project.pk])
        response = self.client.post(url, {"title": "Новая", "description": "Текст", "assignee": self.membership.pk, "due_date": "2027-01-01"})
        self.assertEqual(response.status_code, 302)
        task = Task.objects.get(title="Новая")
        self.assertEqual((task.project, task.creator, task.status, task.assignee), (self.project, self.owner, Task.Status.TODO, self.membership))
        response = self.client.post(url, {"title": "Чужой", "assignee": self.foreign_member.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Task.objects.filter(title="Чужой").exists())
        self.client.post(url, {"title": "   "})
        self.assertFalse(Task.objects.filter(title="").exists())

    def test_permissions_and_validation(self):
        move = reverse("tasks:move", args=[self.project.pk, self.task.pk])
        edit = reverse("tasks:edit", args=[self.project.pk, self.task.pk])
        delete = reverse("tasks:delete", args=[self.project.pk, self.task.pk])
        create = reverse("tasks:create", args=[self.project.pk])
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(move, {"status": "DONE"}).status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "DONE")
        self.assertEqual(self.client.post(move, {"status": "BAD"}).status_code, 400)
        for url in (create, edit, delete):
            self.assertEqual(self.client.post(url, {"title": "Изменено"}).status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(move, {"status": "TODO"}).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(move, {"status": "TODO"}).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(edit, {"title": "Изменено", "assignee": ""}).status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Изменено")
        self.assertEqual(self.client.post(move, {"status": "IN_PROGRESS"}).status_code, 302)
        self.assertEqual(self.client.get(delete).status_code, 405)
        self.assertEqual(self.client.post(delete).status_code, 302)
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())
