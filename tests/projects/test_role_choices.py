from importlib import import_module

from django import forms
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Specialization
from projects.forms import ProjectRoleFormSet
from projects.models import Category, Project, ProjectRole


class ProjectRoleChoiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # TransactionTestCase в общем наборе очищает и миграционные справочники.
        presets = import_module("accounts.migrations.0003_profile_catalogs").SPECIALIZATIONS
        for code, name in presets:
            Specialization.objects.update_or_create(code=code, defaults={"name": name, "is_active": True})
        cls.owner = get_user_model().objects.create_user(email="role-choices@example.org")
        cls.category = Category.objects.create(name="Разработка", slug="development")

    def setUp(self):
        self.client.force_login(self.owner)
        self.url = reverse("projects:create")
        self.catalog = reverse("projects:catalog")

    def payload(self, **overrides):
        return {
            "title": "Новый учебный проект", "description": "Описание проекта",
            "category_id": str(self.category.pk),
            "roles-TOTAL_FORMS": "1", "roles-INITIAL_FORMS": "0",
            "roles-0-role_source": "standard", "roles-0-name": "Backend-разработчик",
            "roles-0-capacity": "2", **overrides,
        }

    def test_ready_list_is_shared_and_available_before_any_vacancy_exists(self):
        catalog = self.client.get(self.catalog)
        creation = self.client.get(self.url)
        form = creation.context["role_formset"].forms[0]
        self.assertIsInstance(form.fields["name"].widget, forms.Select)
        names = [name for value, name in form.fields["name"].widget.choices if value]
        self.assertEqual(names, catalog.context["predefined_role_names"])
        self.assertGreaterEqual(len(names), 15)
        for name in ("Backend-разработчик", "Frontend-разработчик", "UI/UX-дизайнер"):
            self.assertIn(name, names)
        self.assertContains(creation, "+ Добавить свою роль")
        self.assertFalse(ProjectRole.objects.exists())

    def test_catalog_uses_the_same_header_and_banner_as_my_projects(self):
        for url in (self.catalog, reverse("projects:mine"), reverse("applications:mine")):
            response = self.client.get(url)
            self.assertTemplateUsed(response, "workflow.html")
            self.assertContains(response, 'class="pg-hero pg-hero-grid-a"', count=1)
            self.assertContains(response, 'class="catalog-header"', count=1)

    def test_standard_selection_is_canonicalized_and_saved(self):
        response = self.client.post(self.url, self.payload(**{
            "roles-0-name": "  frontend-разработчик  ",
        }))
        project = Project.objects.get()
        self.assertRedirects(response, reverse("projects:detail", args=[project.pk]))
        self.assertEqual(project.roles.get().name, "Frontend-разработчик")

    def test_arbitrary_name_requires_the_custom_path_in_the_new_form(self):
        response = self.client.post(self.url, self.payload(**{"roles-0-name": "Backned-ошибка"}))
        self.assertIn("name", response.context["role_formset"].forms[0].errors)
        self.assertFalse(Project.objects.exists())

    def test_custom_path_requires_a_nonblank_name(self):
        for name in ("", "  ", "x" * 101):
            response = self.client.post(self.url, self.payload(**{
                "roles-0-role_source": "custom", "roles-0-custom_name": name,
            }))
            self.assertIn("custom_name", response.context["role_formset"].forms[0].errors)
        self.assertFalse(Project.objects.exists())

    def test_custom_role_appears_only_when_author_roles_are_enabled(self):
        response = self.client.post(self.url, self.payload(**{
            "roles-0-role_source": "custom", "roles-0-custom_name": " VR-сценарист ",
        }))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ProjectRole.objects.get().name, "VR-сценарист")
        catalog = self.client.get(self.catalog)
        self.assertNotContains(catalog, '<option value="VR-сценарист"')
        enabled = self.client.get(self.catalog, {"custom_roles": "true"})
        self.assertContains(enabled, '<optgroup label="Авторские роли">')
        self.assertContains(enabled, '<option value="VR-сценарист"')
        found = self.client.get(self.catalog, {"custom_roles": "true", "role": "VR-сценарист"})
        self.assertEqual(found.context["project_count"], 1)
        self.assertFalse(found.context["unknown_role"])

    def test_enabling_custom_suggestions_does_not_hide_other_projects(self):
        project = Project.objects.create(author=self.owner, category=self.category, title="Проверка")
        ProjectRole.objects.create(project=project, name="Режиссёр роботов", capacity=1)
        for params in ({}, {"custom_roles": "true"}):
            response = self.client.get(self.catalog, params)
            self.assertEqual(response.context["project_count"], 1)
        legacy = self.client.get(self.catalog, {"role": "Режиссёр роботов"})
        self.assertContains(legacy, 'selected>Режиссёр роботов (авторская роль)</option>')

    def test_custom_toggle_is_validated_and_kept_in_filter_links(self):
        for params in ({"custom_roles": "maybe"}, {"custom_roles": ["true", "false"]}):
            self.assertEqual(self.client.get(self.catalog, params).status_code, 400)
        response = self.client.get(self.catalog, {"custom_roles": "true", "q": "проект"})
        self.assertContains(response, 'name="custom_roles" value="true" checked')
        self.assertTrue(all("custom_roles=true" in chip["remove_url"] for chip in response.context["active_filters"]))

    def test_inactive_presets_are_hidden_and_not_accepted_as_standard(self):
        Specialization.objects.filter(code="backend").update(is_active=False)
        response = self.client.get(self.catalog)
        self.assertNotIn("Backend-разработчик", response.context["predefined_role_names"])
        response = self.client.post(self.url, self.payload())
        self.assertIn("name", response.context["role_formset"].forms[0].errors)
        self.assertFalse(Project.objects.exists())

    def test_switching_modes_works_with_and_without_htmx_without_saving(self):
        for headers in ({}, {"HTTP_HX_REQUEST": "true"}):
            with self.subTest(headers=headers):
                response = self.client.post(self.url, self.payload(action="role_custom:0"), **headers)
                form = response.context["role_formset"].forms[0]
                self.assertTrue(form.is_custom)
                self.assertContains(response, "Название авторской роли")
                self.assertNotContains(response, "Введите название своей роли.")
                self.assertFalse(form.errors)
                self.assertEqual(response.context["role_formset"].total_form_count(), 1)
                if headers:
                    self.assertNotContains(response, "<!doctype html>")
                else:
                    self.assertContains(response, "<!doctype html>")
        self.assertFalse(Project.objects.exists())

    def test_adding_another_role_keeps_a_custom_draft_and_other_fields(self):
        response = self.client.post(self.url, self.payload(
            action="add_role", **{
                "roles-0-role_source": "custom", "roles-0-custom_name": "Сценарист роботов",
                "roles-0-description": "Писать сценарии", "roles-0-capacity": "3",
            },
        ), HTTP_HX_REQUEST="true")
        formset = response.context["role_formset"]
        self.assertEqual(formset.total_form_count(), 2)
        self.assertTrue(formset.forms[0].is_custom)
        self.assertEqual(formset.forms[0]["custom_name"].value(), "Сценарист роботов")
        self.assertEqual(formset.forms[0]["capacity"].value(), "3")
        self.assertEqual(formset.forms[0]["description"].value(), "Писать сценарии")
        self.assertFalse(formset.forms[1].is_custom)
        self.assertFalse(Project.objects.exists())

    def test_standard_and_custom_names_cannot_duplicate_each_other(self):
        data = self.payload(**{
            "roles-TOTAL_FORMS": "2", "roles-1-role_source": "custom",
            "roles-1-custom_name": " backend-разработчик ", "roles-1-capacity": "1",
        })
        formset = ProjectRoleFormSet(data)
        self.assertFalse(formset.is_valid())
        self.assertIn("не должны повторяться", str(formset.non_form_errors()))
