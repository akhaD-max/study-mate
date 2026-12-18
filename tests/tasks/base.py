from django.contrib.auth import get_user_model
from django.test import TestCase

from projects.models import Category, Project, ProjectMember, ProjectRole
from tasks.models import Task


class TaskTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(email="tasks-owner@example.org")
        cls.member = users.create_user(email="tasks-member@example.org")
        cls.other_member = users.create_user(email="tasks-other-member@example.org")
        cls.outsider = users.create_user(email="tasks-outsider@example.org")
        cls.category = Category.objects.create(name="Разработка")
        cls.project = Project.objects.create(
            author=cls.owner, category=cls.category, title="Доска команды", description="Описание",
        )
        cls.other_project = Project.objects.create(
            author=cls.owner, category=cls.category, title="Другой проект", description="Описание",
        )
        cls.role = ProjectRole.objects.create(project=cls.project, name="Разработчик", capacity=2)
        cls.membership = ProjectMember.objects.create(
            project=cls.project, user=cls.member, role=cls.role,
        )
        ProjectMember.objects.create(project=cls.project, user=cls.other_member, role=cls.role)
        cls.other_role = ProjectRole.objects.create(
            project=cls.other_project, name="Дизайнер", capacity=1,
        )
        cls.other_membership = ProjectMember.objects.create(
            project=cls.other_project, user=cls.member, role=cls.other_role,
        )
        cls.task = Task.objects.create(
            project=cls.project, creator=cls.owner, assignee=cls.membership, title="Первая задача",
        )
