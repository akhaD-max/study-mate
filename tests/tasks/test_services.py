from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connections
from django.http import Http404
from django.test import TransactionTestCase

from projects.models import Category, Project, ProjectMember, ProjectRole
from tasks.models import Task
from tasks.services import change_task_status, create_task, update_task

from .base import TaskTestCase

Status = Task.Status


class TaskServiceTests(TaskTestCase):
    def change_status(self, user, status):
        return change_task_status(
            user=user, project_id=self.project.pk, task_id=self.task.pk, new_status=status,
        )

    def set_status(self, status, *, assigned=True):
        Task.objects.filter(pk=self.task.pk).update(
            status=status, assignee=self.membership if assigned else None,
        )

    def test_leader_and_assignee_allowed_transitions(self):
        common_transitions = (
            (Status.TODO, Status.IN_PROGRESS),
            (Status.IN_PROGRESS, Status.TODO),
            (Status.IN_PROGRESS, Status.DONE),
        )
        for user in (self.owner, self.member):
            for old, new in common_transitions:
                with self.subTest(user=user, old=old, new=new):
                    self.set_status(old)
                    self.assertEqual(self.change_status(user, new).status, new)
                    self.task.refresh_from_db()
                    self.assertEqual(self.task.status, new)
        self.set_status(Status.DONE)
        self.assertEqual(self.change_status(self.owner, Status.IN_PROGRESS).status, Status.IN_PROGRESS)

    def test_invalid_transitions_leave_data_intact(self):
        cases = (
            (Status.TODO, Status.DONE, True, "Такой переход недопустим"),
            (Status.DONE, Status.TODO, True, "Такой переход недопустим"),
            (Status.TODO, Status.TODO, True, "Статус не изменился"),
            (Status.TODO, "UNKNOWN", True, "Неизвестный статус"),
            (Status.TODO, Status.IN_PROGRESS, False, "Сначала назначьте исполнителя"),
            (Status.DONE, Status.IN_PROGRESS, False, "Сначала назначьте исполнителя"),
        )
        for old, new, assigned, message in cases:
            with self.subTest(old=old, new=new, assigned=assigned):
                self.set_status(old, assigned=assigned)
                with self.assertRaisesMessage(ValidationError, message):
                    self.change_status(self.owner, new)
                self.task.refresh_from_db()
                self.assertEqual(self.task.status, old)

    def test_assignee_cannot_reopen_and_other_member_cannot_change_status(self):
        with self.assertRaises(PermissionDenied):
            self.change_status(self.other_member, Status.IN_PROGRESS)
        self.set_status(Status.DONE)
        with self.assertRaises(PermissionDenied):
            self.change_status(self.member, Status.IN_PROGRESS)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, Status.DONE)

    def test_service_checks_access_and_object(self):
        for user in (self.outsider, AnonymousUser()):
            with self.subTest(user=user), self.assertRaises(PermissionDenied):
                self.change_status(user, Status.IN_PROGRESS)
        with self.assertRaises(Http404):
            change_task_status(
                user=self.owner, project_id=self.other_project.pk, task_id=self.task.pk,
                new_status=Status.IN_PROGRESS,
            )

    def test_creation_uses_session_creator_and_initial_status(self):
        created = create_task(user=self.owner, project_id=self.project.pk, data={
            "title": "  Новая задача  ", "creator": self.outsider.pk, "status": Status.DONE,
        })
        self.assertEqual(created.title, "Новая задача")
        self.assertEqual(created.creator, self.owner)
        self.assertEqual(created.status, Status.TODO)

    def test_edit_preserves_creator_and_status_when_assignment_changes(self):
        self.set_status(Status.IN_PROGRESS)
        updated = update_task(
            user=self.owner, project_id=self.project.pk, task_id=self.task.pk,
            data={"title": "Новое название", "creator": self.outsider.pk, "status": Status.DONE},
        )
        self.assertEqual(updated.title, "Новое название")
        self.assertIsNone(updated.assignee_id)
        self.assertEqual(updated.creator, self.owner)
        self.assertEqual(updated.status, Status.IN_PROGRESS)

    def test_foreign_membership_rejected_on_create_and_edit(self):
        data = {"title": "Новое название", "assignee": self.other_membership.pk}
        message = "Исполнитель должен быть участником этого проекта."
        with self.assertRaisesMessage(ValidationError, message):
            create_task(user=self.owner, project_id=self.project.pk, data=data)
        with self.assertRaisesMessage(ValidationError, message):
            update_task(
                user=self.owner, project_id=self.project.pk, task_id=self.task.pk, data=data,
            )
        self.task.refresh_from_db()
        self.assertEqual(self.task.title, "Первая задача")
        self.assertEqual(self.task.assignee, self.membership)


class ConcurrentTaskStatusTests(TransactionTestCase):
    def test_concurrent_repeated_transition_is_applied_once(self):
        users = get_user_model().objects
        owner = users.create_user(email="tasks-concurrent-owner@example.org")
        member = users.create_user(email="tasks-concurrent-member@example.org")
        project = Project.objects.create(
            author=owner, category=Category.objects.create(name="Разработка"),
            title="Конкурентное обновление", description="Описание",
        )
        role = ProjectRole.objects.create(project=project, name="Разработчик", capacity=1)
        assignee = ProjectMember.objects.create(project=project, user=member, role=role)
        task = Task.objects.create(
            project=project, creator=owner, assignee=assignee, title="Проверка блокировки",
        )
        start = Barrier(2, timeout=10)

        def move(user):
            try:
                start.wait()
                return change_task_status(
                    user=user, project_id=project.pk, task_id=task.pk, new_status=Status.IN_PROGRESS,
                ).status
            except ValidationError as error:
                return error.messages[0]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(move, (owner, member)))
        self.assertCountEqual(results, [Status.IN_PROGRESS, "Статус не изменился."])
        task.refresh_from_db()
        self.assertEqual(task.status, Status.IN_PROGRESS)
