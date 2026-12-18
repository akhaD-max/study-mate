"""Проверки через сервисы задач, заявок и публичные URL уведомлений."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from applications.models import Application
from applications.services import (
    leave_project,
    review_application,
    submit_application,
    withdraw_application,
)
from notifications.api import timestamp
from notifications.models import Notification
from projects.models import Category, Project, ProjectMember, ProjectRole
from tasks.models import Task
from tasks.services import create_task, update_task
from tests.tasks.base import TaskTestCase


class EventTests(TaskTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other_role.capacity = 2
        cls.other_role.save(update_fields=["capacity"])

    def submit(self):
        return submit_application(
            user=self.outsider, project_id=self.other_project.pk, role_id=self.other_role.pk,
        )

    def assign(self, member):
        return create_task(
            user=self.owner, project_id=member.project_id,
            data={"title": "Проверка", "assignee": member.pk},
        )

    def test_assignment_changes(self):
        task = create_task(user=self.owner, project_id=self.project.pk, data={"title": "Проверка"})
        second = self.project.memberships.get(user=self.other_member)
        self.assertFalse(Notification.objects.exists())
        for member, expected in (
            (self.membership, self.member), (self.membership, None),
            (second, self.other_member), (self.membership, self.member), (None, None),
        ):
            before = set(Notification.objects.values_list("pk", flat=True))
            update_task(
                user=self.owner, project_id=self.project.pk, task_id=task.pk,
                data={"title": task.title, "assignee": member.pk if member else ""},
            )
            new = Notification.objects.exclude(pk__in=before)
            self.assertEqual(Notification.objects.count(), len(before) + int(expected is not None))
            if expected:
                self.assertEqual(new.get().recipient, expected)
                self.assertEqual(new.get().target_id, task.pk)
        own = ProjectMember.objects.create(
            project=self.other_project, user=self.owner, role=self.other_role,
        )
        self.assign(own)
        self.assertFalse(self.owner.received_notifications.exists())

    def test_task_post_to_inbox_and_loss_of_access(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("tasks:create", args=[self.project.pk]), {
            "assignee": self.membership.pk, "title": "Проверка назначения",
        })
        task = Task.objects.get(title="Проверка назначения")
        self.client.force_login(self.member)
        data = self.client.get("/notifications").json()
        self.assertEqual(data["unreadCount"], 1)
        item, = data["items"]
        notice = Notification.objects.get()
        self.assertEqual(item, {
            "type": "task_assigned", "message": "Вам назначена задача.",
            "projectId": str(self.project.pk), "projectTitle": self.project.title,
            "id": str(notice.pk), "targetId": str(task.pk),
            "createdAt": timestamp(notice.created_at), "readAt": None,
            "targetUrl": f"/tasks/{self.project.pk}/#tk-task-{task.pk}",
        })
        self.assertEqual(self.client.get(item["targetUrl"]).status_code, 200)
        leave_project(user=self.member, project_id=self.project.pk)
        hidden = self.client.get("/notifications").json()["items"][0]
        self.assertIsNone(hidden["targetUrl"])
        self.assertIsNone(hidden["projectTitle"])
        self.assertEqual(self.client.get(item["targetUrl"]).status_code, 404)
        self.assertEqual(self.client.patch(f"/notifications/{notice.pk}/read").status_code, 200)

    def test_submission_duplicate_and_withdrawal(self):
        app = self.submit()
        with self.assertRaises(ValidationError):
            self.submit()
        notice = Notification.objects.get()
        self.assertEqual(notice.target_id, app.pk)
        self.assertEqual(notice.recipient, self.owner)
        self.assertEqual(notice.type, "application_submitted")
        self.assertEqual(notice.message, "Поступила новая заявка в проект.")
        self.client.force_login(self.owner)
        item = self.client.get("/notifications").json()["items"][0]
        self.assertEqual(
            item["targetUrl"],
            f"/projects/{self.other_project.pk}/applications/?status=all#application-{app.pk}",
        )
        self.assertContains(self.client.get(item["targetUrl"]), f'id="application-{app.pk}"')
        withdraw_application(user=self.outsider, application_id=app.pk)
        hidden, = self.client.get("/notifications").json()["items"]
        self.assertIsNone(hidden["projectTitle"])
        self.assertIsNone(hidden["targetUrl"])

    def test_decisions_and_repeats(self):
        for accept, message in ((False, "Ваша заявка отклонена."), (True, "Ваша заявка принята.")):
            app = self.submit()
            for _ in range(2):
                review_application(user=self.owner, application_id=app.pk, accept=accept)
            with self.assertRaises(ValidationError):
                review_application(user=self.owner, application_id=app.pk, accept=not accept)
            notice = self.outsider.received_notifications.get(target_id=app.pk)
            self.assertEqual(notice.type, "application_decided")
            self.assertEqual(notice.message, message)
            self.client.force_login(self.outsider)
            item = self.client.get("/notifications").json()["items"][0]
            self.assertEqual(item["targetUrl"], f"/applications/?status=all#application-{app.pk}")
            self.assertContains(self.client.get(item["targetUrl"]), f'id="application-{app.pk}"')

    def test_write_failure_rolls_back_business_changes(self):
        with patch.object(Notification.objects, "create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                self.assign(self.membership)
            with self.assertRaises(IntegrityError):
                self.submit()
        self.assertFalse(Task.objects.filter(title="Проверка").exists())
        self.assertFalse(Application.objects.exists())
        app = self.submit()
        with (
            patch.object(Notification.objects, "create", side_effect=IntegrityError),
            self.assertRaises(IntegrityError),
        ):
            review_application(user=self.owner, application_id=app.pk, accept=True)
        app.refresh_from_db()
        self.assertEqual(app.status, "pending")
        self.assertFalse(ProjectMember.objects.filter(user=self.outsider).exists())
        self.assertEqual(Notification.objects.count(), 1)

    def test_assignment_update_failure_and_outer_rollback(self):
        from django.db import transaction

        previous_title = self.task.title
        with (
            patch.object(Notification.objects, "create", side_effect=IntegrityError),
            self.assertRaises(IntegrityError),
        ):
            update_task(
                user=self.owner, project_id=self.project.pk, task_id=self.task.pk,
                data={"title": "Изменено", "assignee": self.project.memberships.get(user=self.other_member).pk},
            )
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_id, self.membership.pk)
        self.assertEqual(self.task.title, previous_title)
        self.assertFalse(Notification.objects.exists())
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.assign(self.membership)
            raise RuntimeError("Rollback outer transaction")
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Task.objects.filter(title="Проверка").exists())

    def test_isolation_and_idempotent_patch(self):
        task = self.assign(self.membership)
        notice = Notification.objects.get()
        url = reverse("notifications:read", args=[notice.pk])
        client = Client(enforce_csrf_checks=True)
        client.get("/accounts/login/")
        client.force_login(self.owner)
        headers = {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
        self.assertEqual(client.get("/notifications").json(), {"items": [], "unreadCount": 0})
        foreign = client.patch(url, **headers)
        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(foreign.content, client.patch(f"/notifications/{uuid4()}/read", **headers).content)
        client.force_login(self.member)
        self.assertEqual(client.get("/notifications").json()["unreadCount"], 1)
        first = client.patch(url, **headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), client.patch(url, **headers).json())
        notice.refresh_from_db()
        self.assertEqual(first.json(), {"id": str(notice.pk), "readAt": timestamp(notice.read_at)})
        self.assertEqual(client.get("/notifications").json()["unreadCount"], 0)
        task.refresh_from_db()
        self.assertEqual(task.status, "TODO")

    def test_cursor_order_count_and_batched_targets(self):
        self.assign(self.membership)
        self.client.force_login(self.member)
        with self.assertNumQueries(8):
            self.client.get("/notifications")
        Notification.objects.bulk_create([
            Notification(recipient=self.member, project=self.project, type="task_assigned",
                         target_id=self.task.pk, message="Вам назначена задача.")
            for _ in range(50)
        ])
        Notification.objects.update(created_at=timezone.now())
        with self.assertNumQueries(8):
            first = self.client.get("/notifications").json()
        last = first["items"][-1]
        rest = self.client.get("/notifications", {
            "beforeId": last["id"], "beforeCreatedAt": last["createdAt"],
        }).json()
        self.assertEqual((len(first["items"]), len(rest["items"])), (50, 1))
        self.assertEqual((first["unreadCount"], rest["unreadCount"]), (51, 51))
        ids = [row["id"] for row in first["items"] + rest["items"]]
        self.assertEqual(ids, sorted(set(ids), reverse=True))
        self.client.patch(f"/notifications/{ids[-1]}/read")
        self.assertEqual(self.client.get("/notifications").json()["unreadCount"], 50)

    def test_unavailable_targets_hide_project_and_url(self):
        # Legacy-события вне объёма не попадают в выдачу и счётчик.
        for kind, target in (
            ("invitation_received", uuid4()), ("task_assigned", self.task.pk),
        ):
            Notification.objects.create(
                project=self.other_project, recipient=self.member, type=kind,
                target_id=target, message="Событие проекта.",
            )
        self.client.force_login(self.member)
        data = self.client.get("/notifications").json()
        self.assertEqual(data["unreadCount"], 1)
        legacy = Notification.objects.get(type="invitation_received")
        self.assertEqual(self.client.patch(f"/notifications/{legacy.pk}/read").status_code, 404)
        self.assertEqual(len(data["items"]), 1)
        for item in data["items"]:
            self.assertIsNone(item["projectTitle"])
            self.assertIsNone(item["targetUrl"])

    def test_internal_error_does_not_expose_details(self):
        self.client.force_login(self.member)
        with (
            patch("notifications.views.notification_page", side_effect=RuntimeError("secret")),
            self.assertLogs("notifications.middleware", level="ERROR"),
        ):
            response = self.client.get("/notifications")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["error"]["code"], "internal_error")
        self.assertNotIn(b"secret", response.content)


class ConcurrentNotificationTests(TransactionTestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(email="owner@example.org")
        self.user = users.create_user(email="member@example.org")
        self.project = Project.objects.create(
            author=self.owner, category=Category.objects.create(name="Разработка"), title="Проект",
        )
        self.role = ProjectRole.objects.create(project=self.project, name="Разработчик", capacity=1)

    def test_concurrent_assignments_and_decisions(self):
        app = submit_application(user=self.user, project_id=self.project.pk, role_id=self.role.pk)
        start = Barrier(2, timeout=10)

        def accept():
            return review_application(user=self.owner, application_id=app.pk, accept=True)

        def run(operation):
            try:
                start.wait()
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(run, [accept, accept]))
            self.assertEqual(Notification.objects.filter(type="application_decided").count(), 1)
            member = ProjectMember.objects.get(user=self.user)
            task = create_task(user=self.owner, project_id=self.project.pk, data={"title": "Задача"})

            def assign():
                return update_task(
                    user=self.owner, project_id=self.project.pk, task_id=task.pk,
                    data={"title": task.title, "assignee": member.pk},
                )

            list(pool.map(run, [assign, assign]))
            self.assertEqual(Notification.objects.get(target_id=task.pk).recipient, self.user)

    def test_two_clients_keep_first_read_time(self):
        submit_application(user=self.user, project_id=self.project.pk, role_id=self.role.pk)
        notice = Notification.objects.get()
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.owner)
        start = Barrier(2, timeout=10)

        def read(client):
            try:
                start.wait()
                response = client.patch(f"/notifications/{notice.pk}/read")
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(read, clients))
        notice.refresh_from_db()
        expected = {"id": str(notice.pk), "readAt": timestamp(notice.read_at)}
        self.assertEqual(results, [(200, expected)] * 2)
        self.assertEqual(clients[0].get("/notifications").json()["unreadCount"], 0)


    def test_concurrent_accept_against_reject(self):
        app = submit_application(user=self.user, project_id=self.project.pk, role_id=self.role.pk)
        start = Barrier(2, timeout=10)

        def decide(accept):
            try:
                start.wait()
                try:
                    review_application(user=self.owner, application_id=app.pk, accept=accept)
                    return True
                except ValidationError:
                    return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(decide, [True, False]))
        self.assertEqual(sum(outcomes), 1)
        app.refresh_from_db()
        notice = Notification.objects.get(recipient=self.user, target_id=app.pk)
        accepted = app.status == Application.Status.ACCEPTED
        self.assertEqual(notice.message, "Ваша заявка принята." if accepted else "Ваша заявка отклонена.")
        self.assertEqual(ProjectMember.objects.filter(user=self.user).exists(), accepted)
