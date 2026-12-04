from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from projects.models import Category, Project, ProjectRole


class CatalogRenderingTests(SimpleTestCase):
    def setUp(self):
        self.queryset = MagicMock()
        for method in ("select_related", "annotate", "prefetch_related", "filter"):
            getattr(self.queryset, method).return_value = self.queryset
        self.queryset.order_by.return_value = []
        project_patch = patch(
            "projects.selectors.Project.objects.all", return_value=self.queryset
        )
        category_patch = patch("projects.views.Category.objects.all", return_value=[])
        project_patch.start()
        category_patch.start()
        role_patch = patch("projects.views.list_catalog_role_names", return_value=[])
        preset_patch = patch("projects.views.list_predefined_role_names", return_value=[])
        role_patch.start()
        preset_patch.start()
        self.addCleanup(role_patch.stop)
        self.addCleanup(preset_patch.stop)
        self.addCleanup(project_patch.stop)
        self.addCleanup(category_patch.stop)
        self.url = reverse("main:catalog")

    def test_empty_database_has_no_demo_cards(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Пока нет проектов")
        self.assertContains(response, "Найдено проектов: 0")
        self.assertContains(response, "css/catalog.css")
        self.assertNotContains(response, '<article class="catalog-card')
        self.assertNotContains(response, "Личный кабинет")
        self.assertNotContains(response, "Не обязательно")
        self.assertNotContains(response, "cdn.tailwindcss.com")

    def test_htmx_fragment_and_history_restore(self):
        response = self.client.get(self.url, HTTP_HX_REQUEST="true")
        self.assertContains(response, 'id="catalog-content"')
        self.assertNotContains(response, "<!doctype html>")
        self.assertIn("HX-Request", response.headers["Vary"])
        restored = self.client.get(
            self.url, HTTP_HX_REQUEST="true", HTTP_HX_HISTORY_RESTORE_REQUEST="true"
        )
        self.assertContains(restored, "<!doctype html>")

    def test_render_real_model_attributes_and_escape_title(self):
        author = get_user_model()(email="author@example.com", full_name="Автор")
        category = Category(name="Наука", slug="science")
        project = Project(title="Проект <script>", author=author, category=category)
        role = ProjectRole(name="Python", capacity=3, project=project)
        role._occupied_count = 1
        project.catalog_roles = [role]
        project.member_count = 1
        self.queryset.order_by.return_value = [project]
        response = self.client.get(self.url)
        self.assertContains(response, "Проект &lt;script&gt;")
        self.assertContains(response, "Автор</a>", html=False)
        self.assertContains(response, "· Наука")
        self.assertContains(response, "Python — свободных мест: 2")
        self.assertNotContains(response, "Проект <script>")

    def test_filters_and_invalid_sort(self):
        response = self.client.get(
            self.url, {"direction": "science", "q": "робот", "sort": "invalid"}
        )
        self.queryset.filter.assert_any_call(category__slug="science")
        self.queryset.order_by.assert_called_once_with("-created_at", "pk")
        self.assertContains(response, "Проекты с такими параметрами не найдены")
        self.assertContains(response, "Сбросить фильтры")
        self.assertContains(response, 'value="робот"')

    def test_active_filters_show_selected_conditions_with_remove_links(self):
        response = self.client.get(
            self.url,
            {"direction": "science", "role": "Backend", "q": "робот", "sort": "oldest"},
        )
        html = response.content.decode()
        self.assertContains(response, 'class="catalog-active-filters"')
        self.assertContains(response, "Поиск:")
        self.assertContains(response, "Роль:")
        self.assertContains(response, "Сортировка:")
        # Название направления берётся из Category; в make-объекте его нет,
        # поэтому проверяем слаг как запасной вариант подписи.
        self.assertIn("Направление:", html)
        # Чип поиска удаляет только q: остальные условия остаются в ссылке.
        self.assertIn('href="/projects/?direction=science&amp;role=Backend&amp;sort=oldest"', html)
        self.assertIn('hx-target="#catalog-content"', html)

    def test_open_only_chip_toggles_recruitment_mode(self):
        # Открытый набор — фильтр по умолчанию: он виден всегда и переключается.
        response = self.client.get(self.url)
        self.assertContains(response, "Набор:")
        self.assertContains(response, "Открыт")
        self.assertNotContains(response, "catalog-active-filters-reset")
        toggled = self.client.get(self.url, {"open_only": "false"})
        self.assertContains(toggled, "Все проекты")
        self.assertContains(toggled, "Сбросить всё")

    def test_sort_modes_use_database_ordering(self):
        for sort, expected in (
            ("newest", ("-created_at", "pk")),
            ("oldest", ("created_at", "pk")),
            ("members", ("-member_count", "-created_at", "pk")),
            ("fewer_members", ("member_count", "-created_at", "pk")),
        ):
            with self.subTest(sort=sort):
                self.queryset.order_by.reset_mock()
                response = self.client.get(self.url, {"sort": sort})
                self.assertEqual(response.status_code, 200)
                self.queryset.order_by.assert_called_once_with(*expected)

    def test_pagination_links_preserve_filters(self):
        author = get_user_model()(email="author@example.com")
        category = Category(name="Наука", slug="science")
        projects = []
        for index in range(13):
            project = Project(title=f"Проект {index}", author=author, category=category)
            project.catalog_roles = []
            project.member_count = 0
            projects.append(project)
        self.queryset.order_by.return_value = projects
        response = self.client.get(self.url, {"q": "Проект", "direction": "science"})
        self.assertContains(response, "Страница 1 из 2")
        self.assertContains(response, "direction=science")
        self.assertContains(response, "page=2")
        response = self.client.get(self.url, {"page": 2})
        self.assertContains(response, "Проект 12")


class CatalogDatabaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = get_user_model().objects.create_user(
            "author@example.com", "Password!"
        )
        cls.category = Category.objects.create(name="Наука", slug="science")
        cls.other_category = Category.objects.create(name="Дизайн", slug="design")
        cls.project = Project.objects.create(
            author=cls.author,
            category=cls.category,
            title="Робот",
            description="Научная работа",
        )
        ProjectRole.objects.create(project=cls.project, name="Python", capacity=2)
        Project.objects.create(
            author=cls.author, category=cls.other_category, title="Макет"
        )
        Project.objects.create(
            author=cls.author,
            category=cls.category,
            title="Закрытый",
            status="completed",
        )

    def test_only_existing_open_projects_and_roles(self):
        response = self.client.get(reverse("main:catalog"))
        self.assertContains(response, "Робот")
        self.assertNotContains(response, ">Макет<")
        self.assertNotContains(response, "Закрытый")
        self.assertContains(response, "Python")
        self.assertEqual(response.context["project_count"], 1)

    def test_category_search_and_empty_result(self):
        url = reverse("main:catalog")
        response = self.client.get(url, {"direction": "science", "q": "РОБОТ"})
        self.assertEqual(response.context["project_count"], 1)
        self.assertContains(response, "Робот")
        self.assertNotContains(response, ">Макет<")
        response = self.client.get(url, {"direction": "design", "q": "робот"})
        self.assertEqual(response.context["project_count"], 0)
        self.assertContains(response, "Проекты с такими параметрами не найдены")

    def test_empty_database(self):
        Project.objects.all().delete()
        response = self.client.get(reverse("main:catalog"))
        self.assertContains(response, "Пока нет проектов")
        self.assertNotContains(response, '<article class="catalog-card')

    def test_empty_result_offers_reset_inside_empty_state(self):
        url = reverse("main:catalog")
        response = self.client.get(url, {"q": "нет такого проекта"})
        self.assertContains(response, "Проекты с такими параметрами не найдены")
        # Одна ссылка сброса в панели фильтров и одна — в самом пустом состоянии.
        self.assertContains(response, "Сбросить фильтры", count=2)
        empty_state = response.content.decode().split('class="catalog-empty" role="status"', 1)[1]
        self.assertIn("Сбросить фильтры", empty_state)
        self.assertIn('hx-target="#catalog-content"', empty_state)

    def test_empty_database_versus_empty_result_without_semantic_filters(self):
        Project.objects.all().delete()
        url = reverse("main:catalog")
        # page, sort и неизвестные параметры — не условия поиска: данных просто нет.
        for params in ({"page": "2"}, {"sort": "oldest"}, {"utm_source": "link"}):
            with self.subTest(params=params):
                response = self.client.get(url, params)
                self.assertContains(response, "Пока нет проектов")
        # Смысловые условия превращают пустую базу в пустую выдачу.
        for params in (
            {"q": "робот"},
            {"direction": "science"},
            {"role": "Python"},
            {"open_only": "false"},
        ):
            with self.subTest(params=params):
                response = self.client.get(url, params)
                self.assertContains(response, "Проекты с такими параметрами не найдены")

    def test_invalid_open_only_repeat_keeps_selected_option(self):
        response = self.client.get(
            reverse("main:catalog"), {"open_only": ["false", "false"]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'value="false" checked', status_code=400)
        self.assertContains(response, "Передайте параметр один раз", status_code=400)

    def test_query_count_does_not_grow_with_cards(self):
        for index in range(5):
            Project.objects.create(
                title=f"Новый {index}", author=self.author, category=self.category
            )
        # Count + projects + prefetched roles + categories + used names + presets.
        with self.assertNumQueries(6):
            self.client.get(reverse("main:catalog"))
