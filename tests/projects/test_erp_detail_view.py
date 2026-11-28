"""Интеграционные тесты информационной страницы проекта с ERP-адаптером.

Проверяется полный путь: HTTP → view → resolve_project_description →
адаптер/фолбэк → шаблон. Сеть не используется: ERP подменяется через
unittest.mock; БД — тестовая PostgreSQL (как в остальном наборе).
Django TestCase не принимает pytest-фикстуры, поэтому окружение
управляется напрямую с восстановлением в addCleanup.
"""

import os
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from projects.erp.exceptions import ERPUnavailableError
from projects.models import Category, Project, ProjectRole

LOCAL_DESCRIPTION = "Локальное-описание-12345"
ERP_DESCRIPTION = "ERP-маркер-описания-98765"


def erp_payload(description):
    return {
        "name": "ERP Project",
        "description": description,
        "status": "OPEN",
        "direction": "Разработка",
    }


class FakeErpClient:
    """Подмена ERPClient: возвращает заранее заданную полезную нагрузку."""

    def __init__(self, description):
        self.description = description

    def fetch_project(self, project_id):
        return erp_payload(self.description)


class ErpDetailViewTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.author = users.create_user(email="author@example.com", password="secret123")
        self.student = users.create_user(email="student@example.com", password="secret123")
        self.project = Project.objects.create(
            author=self.author,
            category=Category.objects.create(name="Development"),
            title="Test project",
            description=LOCAL_DESCRIPTION,
        )
        ProjectRole.objects.create(project=self.project, name="Backend", capacity=1)
        self.url = reverse("projects:detail", args=[self.project.pk])
        self.client.force_login(self.student)
        # Тесты должны быть независимы от ERP_API_BASE_URL окружения.
        self._saved_env = os.environ.pop("ERP_API_BASE_URL", None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        os.environ.pop("ERP_API_BASE_URL", None)
        if self._saved_env is not None:
            os.environ["ERP_API_BASE_URL"] = self._saved_env

    def _enable_erp(self, *, description=ERP_DESCRIPTION, client=None):
        os.environ["ERP_API_BASE_URL"] = "http://erp.test"
        fake_client = client if client is not None else FakeErpClient(description)
        patcher = mock.patch(
            "projects.erp.services.ERPClient.from_env", lambda: fake_client
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_local_description_when_erp_not_configured(self):
        response = self.client.get(self.url)
        self.assertContains(response, LOCAL_DESCRIPTION)
        self.assertNotContains(response, "Описание получено из ERP")

    def test_erp_description_is_rendered_when_erp_enabled(self):
        self._enable_erp()
        response = self.client.get(self.url)
        self.assertContains(response, ERP_DESCRIPTION)
        self.assertNotContains(response, LOCAL_DESCRIPTION)
        self.assertContains(response, "Описание получено из ERP")

    def test_local_description_fallback_when_erp_fails(self):
        os.environ["ERP_API_BASE_URL"] = "http://erp.test"

        def broken_from_env():
            raise ERPUnavailableError("нет сети")

        patcher = mock.patch(
            "projects.erp.services.ERPClient.from_env", broken_from_env
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        response = self.client.get(self.url)
        self.assertContains(response, LOCAL_DESCRIPTION)
        self.assertNotContains(response, "Описание получено из ERP")

    def test_empty_erp_description_shows_placeholder(self):
        self._enable_erp(description="")
        response = self.client.get(self.url)
        self.assertContains(response, "Автор пока не добавил описание проекта.")
        self.assertContains(response, "Описание получено из ERP")
