from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from applications.models import Application
from projects.models import Category, Project, ProjectMember, ProjectRole


class TeamSpaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(email="owner@example.org", full_name="Руководитель теста")
        cls.member = users.create_user(email="member@example.org", full_name="Участник теста")
        cls.candidate = users.create_user(email="candidate@example.org", full_name="Кандидат теста")
        cls.other = users.create_user(email="other@example.org")
        cls.project = Project.objects.create(
            author=cls.owner, category=Category.objects.create(name="Разработка"),
            title="Учебный проект", description="Актуальное описание проекта",
        )
        cls.full_role = ProjectRole.objects.create(
            project=cls.project, name="Разработка", capacity=1,
        )
        cls.open_role = ProjectRole.objects.create(
            project=cls.project, name="Тестирование", capacity=1,
            description="Проверять сценарии",
        )
        ProjectRole.objects.create(
            project=cls.project, name="Закрытая позиция", capacity=3, is_open=False,
        )
        ProjectMember.objects.create(project=cls.project, user=cls.member, role=cls.full_role)
        cls.application = Application.objects.create(
            project=cls.project, user=cls.candidate, role=cls.open_role,
        )

    def setUp(self):
        self.team = reverse("projects:team", args=[self.project.pk])
        self.detail = reverse("projects:detail", args=[self.project.pk])
        self.apply = reverse("applications:submit", args=[self.project.pk])

    def test_access_and_current_team_data(self):
        self.assertEqual(self.client.get(self.team).status_code, 302)
        for user in (self.candidate, self.other):
            self.client.force_login(user)
            for headers in ({}, {"HX-Request": "true"}):
                response = self.client.get(self.team, headers=headers)
                self.assertNotContains(response, self.project.description, status_code=404)
                self.assertNotContains(response, self.member.full_name, status_code=404)
            for url in (self.detail, self.apply):
                response = self.client.get(url)
                self.assertNotContains(response, self.member.full_name)
                self.assertNotContains(response, self.team)

        for user in (self.owner, self.member):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse("projects:mine")), self.team)
            response = self.client.get(self.team)
            self.assertContains(response, self.project.description)
            for teammate in (self.owner, self.member):
                profile_url = reverse("profiles:detail", args=[teammate.pk])
                # Имя участника и отдельная кнопка ведут на один профиль.
                self.assertContains(
                    response,
                    f'<a class="pg-member-name" href="{profile_url}">{teammate.full_name}</a>',
                    count=1, html=True,
                )
                self.assertContains(response, f'href="{profile_url}"', count=2)
            # Раздел «Кого ждём» убран с рабочего пространства — описания ролей нет.
            self.assertNotContains(response, self.open_role.description)
            self.assertNotContains(response, "Кого ждём в команду")
            self.assertNotContains(response, self.candidate.full_name)
            self.assertNotContains(response, "Закрытая позиция")
            self.assertEqual(response.context["open_roles"], [self.open_role])
            self.assertEqual(response.context["free_places_total"], 1)
            self.assertIn("no-store", response.headers["Cache-Control"])

    def test_workspace_layout_and_actions(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.team)
        self.assertContains(response, "Карточка проекта")
        self.assertContains(response, "Чат")
        self.assertContains(response, "Задачи")
        self.assertContains(response, 'aria-controls="pg-panel-tasks"')
        self.assertContains(response, reverse("tasks:board", args=[self.project.pk]))
        # Статистика мест/ролей убрана с рабочего пространства.
        self.assertNotContains(response, "Свободных мест")
        self.assertNotContains(response, "Ролей в наборе")
        # Общая шапка содержит «Мои проекты», дублирующей нижней ссылки нет.
        self.assertContains(response, reverse("projects:mine"), count=1)
        self.assertNotContains(response, "Входящие заявки")
        self.assertContains(response, reverse("projects:detail", args=[self.project.pk]))

        # Участник: настоящая красная кнопка выхода (POST-форма, не ссылка).
        self.client.force_login(self.member)
        response = self.client.get(self.team)
        leave_url = reverse("applications:leave", args=[self.project.pk])
        self.assertContains(
            response,
            f'<form method="post" action="{leave_url}">',
            html=False,
        )
        self.assertContains(response, 'class="pg-leave-btn"', count=1)
        self.assertContains(response, "Покинуть проект")
        self.assertNotContains(response, 'class="pg-withdraw-btn"')

        # Руководитель не выходит из проекта — кнопки нет.
        self.client.force_login(self.owner)
        response = self.client.get(self.team)
        self.assertNotContains(response, "Покинуть проект")
        self.assertNotContains(response, "pg-leave-btn")

    def test_detail_team_tab_only_for_members(self):
        # Гость: вкладки и состава нет.
        self.client.force_login(self.other)
        response = self.client.get(self.detail)
        self.assertNotContains(response, 'role="tablist"')
        self.assertNotContains(response, "pg-tab-team")
        self.assertNotContains(response, self.member.full_name)
        self.assertNotContains(response, self.owner.full_name)

        # Кандидат с pending-заявкой: вкладка и имена не показываются.
        self.client.force_login(self.candidate)
        response = self.client.get(self.detail)
        self.assertNotContains(response, 'role="tablist"')
        self.assertNotContains(response, "pg-tab-team")
        self.assertNotContains(response, self.member.full_name)

        # Владелец: вкладка «Команда», состав, ссылки на профили.
        self.client.force_login(self.owner)
        response = self.client.get(self.detail)
        self.assertContains(response, 'role="tablist"')
        self.assertContains(response, "О проекте")
        self.assertContains(response, "Участники")
        self.assertContains(response, 'id="pg-tab-team"')
        self.assertContains(response, self.member.full_name)
        self.assertContains(response, "Автор проекта")
        profile_url = reverse("profiles:detail", args=[self.member.pk])
        self.assertContains(response, profile_url)
        self.assertEqual(response.context["team_roster"][0]["role_label"], "Автор проекта")
        self.assertEqual(response.context["team_roster"][1]["full_name"], self.member.full_name)

        # Принятый участник: та же вкладка, состав, рабочее пространство и красная кнопка выхода.
        self.client.force_login(self.member)
        response = self.client.get(self.detail)
        self.assertContains(response, 'id="pg-tab-team"')
        self.assertContains(response, self.owner.full_name)
        self.assertContains(response, self.member.full_name)
        self.assertContains(response, self.full_role.name)
        self.assertContains(response, "Рабочее пространство")
        self.assertContains(response, self.team, count=1)
        self.assertContains(response, 'class="pg-leave-btn"', count=1)
        self.assertContains(response, "Покинуть проект")
        self.assertNotContains(response, 'class="pg-withdraw-btn"')

        # Руководитель: ссылка на пространство есть, кнопки выхода — нет.
        self.client.force_login(self.owner)
        response = self.client.get(self.detail)
        self.assertContains(response, "Рабочее пространство")
        self.assertContains(response, self.team, count=1)
        self.assertNotContains(response, "Покинуть проект")
        self.assertNotContains(response, "pg-leave-btn")

    def test_acceptance_and_leaving_change_access_and_vacancies(self):
        self.client.force_login(self.owner)
        accept = reverse("applications:accept", args=[self.application.pk])
        self.assertEqual(self.client.post(accept).status_code, 302)

        self.client.force_login(self.candidate)
        response = self.client.get(self.team)
        self.assertContains(response, self.candidate.full_name)
        # Роли больше не показываются в рабочем пространстве.
        self.assertNotContains(response, "Кого ждём в команду")
        self.assertEqual(response.context["free_places_total"], 0)

        leave = reverse("applications:leave", args=[self.project.pk])
        self.assertEqual(self.client.post(leave).status_code, 302)
        self.assertEqual(self.client.get(self.team).status_code, 404)

        self.client.force_login(self.owner)
        response = self.client.get(self.team)
        self.assertNotContains(response, self.candidate.full_name)
        self.assertEqual(response.context["open_roles"], [self.open_role])
        self.assertEqual(response.context["free_places_total"], 1)

        self.project.status = Project.Status.IN_PROGRESS
        self.project.save(update_fields=["status"])
        # Статус в наборе меняется, но секция ролей на странице больше нет.
        self.assertNotContains(self.client.get(self.team), "Кого ждём в команду")
