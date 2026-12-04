from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.forms import BaseFormSet, formset_factory

from accounts.models import Skill

from .models import Category
from .selectors import list_categories, list_predefined_role_names


class CatalogFilterForm(forms.Form):
    """Проверяем GET так же, как данные обычной формы, до обращения к поиску.

    Не используем ChoiceField для направления/роли: корректное, но уже удалённое
    значение из сохранённой ссылки должно дать пустую выдачу, а не ошибку формы.
    Списки вариантов для интерфейса при этом всегда загружаются из БД.
    """

    q = forms.CharField(
        required=False, max_length=200,
        error_messages={"max_length": "Введите не более 200 символов"},
    )
    direction = forms.SlugField(
        required=False, max_length=100, allow_unicode=True,
        error_messages={"invalid": "Некорректный формат направления"},
    )
    role = forms.CharField(required=False, max_length=100)
    custom_roles = forms.ChoiceField(
        required=False,
        choices=[("true", "Показать авторские роли"), ("false", "Только готовый список")],
        error_messages={"invalid_choice": "Некорректный выбор списка ролей"},
    )
    open_only = forms.ChoiceField(
        choices=[("true", "Только с открытым набором"), ("false", "Все проекты")],
        error_messages={
            "required": "Укажите open_only=true или open_only=false.",
            "invalid_choice": "Укажите open_only=true или open_only=false.",
        },
    )
    sort = forms.CharField(required=False)
    page = forms.CharField(required=False)

    def __init__(self, data):
        data = data.copy()
        # Отсутствие параметра и пустая строка — разные случаи. Пустую строку
        # для open_only не подменяем default: она должна получить HTTP 400.
        if "open_only" not in data:
            data["open_only"] = "true"
        super().__init__(data)

    def clean_open_only(self):
        # bool("false") даёт True; разбираем строковое значение явно.
        return self.cleaned_data["open_only"] == "true"

    def clean_custom_roles(self):
        return self.cleaned_data["custom_roles"] == "true"

    def clean_sort(self):
        value = self.cleaned_data["sort"]
        return value if value in {"newest", "oldest", "members", "fewer_members"} else "newest"

    def clean(self):
        cleaned = super().clean()
        for name in self.fields:
            if len(self.data.getlist(name)) > 1:
                self.add_error(name, "Передайте параметр один раз")
        return cleaned


class ProjectCreateForm(forms.Form):
    title = forms.CharField(label="Название", min_length=3, max_length=100)
    description = forms.CharField(label="Описание", max_length=5000, widget=forms.Textarea)
    category_id = forms.ModelChoiceField(label="Категория", queryset=Category.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category_id"].queryset = list_categories()


class RoleSkillsField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, skill):
        return skill.name if skill.is_active else f"{skill.name} (Неактивен)"

    def prepare_value(self, value):
        values = super().prepare_value(value)
        if isinstance(values, (list, tuple)):
            return [self._normalize_uuid(item) for item in values]
        return values

    def _normalize_uuid(self, value):
        try:
            return str(Skill._meta.pk.to_python(value))
        except ValidationError:
            return value


class RoleSkillsForm(forms.Form):
    description = forms.CharField(
        label="Требования к роли",
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text=(
            "Коротко опишите, что должен уметь участник этой роли. "
            "Текст раскрывается на странице проекта рядом с названием роли."
        ),
    )
    required_skills = RoleSkillsField(
        label="Обязательные навыки",
        queryset=Skill.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        error_messages={
            "invalid_choice": "Выберите доступные навыки из справочника.",
            "invalid_pk_value": "Выберите навыки из справочника.",
        },
    )

    def __init__(self, *args, role=None, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = Q(is_active=True)
        if role is not None:
            selected = list(role.required_skills.values_list("pk", flat=True))
            allowed |= Q(pk__in=selected)
            self.initial.setdefault("required_skills", selected)
        self.fields["required_skills"].queryset = Skill.objects.filter(allowed)


class ProjectRoleForm(RoleSkillsForm):
    field_order = ("role_source", "name", "custom_name", "capacity", "description", "required_skills")
    role_source = forms.ChoiceField(
        choices=[("standard", "Готовая роль"), ("custom", "Авторская роль")],
        initial="standard", widget=forms.HiddenInput,
    )
    name = forms.CharField(label="Название роли", max_length=100, required=False)
    custom_name = forms.CharField(label="Название авторской роли", max_length=100, required=False)
    capacity = forms.IntegerField(label="Количество мест", min_value=1, max_value=20)

    def __init__(self, data=None, *args, role_presets=None, **kwargs):
        names = list(list_predefined_role_names()) if role_presets is None else role_presets
        self.preset_names = {name.casefold(): name for name in names}
        prefix = kwargs.get("prefix")
        source_key = f"{prefix}-role_source" if prefix else "role_source"
        name_key = f"{prefix}-name" if prefix else "name"
        custom_key = f"{prefix}-custom_name" if prefix else "custom_name"
        if data is not None and source_key not in data:
            # Сохраняем контракт сервиса и старые формы, где передавался только name.
            data = data.copy()
            name = data.get(name_key, "").strip()
            data[source_key] = "standard"
            if name and name.casefold() not in self.preset_names:
                data[source_key] = "custom"
                data[custom_key] = name
        if data is not None and data.get(source_key) == "standard":
            name = data.get(name_key, "").strip()
            if name.casefold() in self.preset_names:
                data = data.copy()
                data[name_key] = self.preset_names[name.casefold()]
        super().__init__(data, *args, **kwargs)
        self.fields["name"].widget = forms.Select(
            choices=[("", "Выберите готовую роль"), *((name, name) for name in names)],
        )
        self.is_custom = self["role_source"].value() == "custom"

    def clean(self):
        cleaned = super().clean()
        source = cleaned.get("role_source")
        if source == "custom":
            name = cleaned.get("custom_name", "")
            if not name and "custom_name" not in self.errors:
                self.add_error("custom_name", "Введите название своей роли.")
        else:
            name = cleaned.get("name", "")
            if "name" not in self.errors and name.casefold() not in self.preset_names:
                self.add_error("name", "Выберите роль из готового списка или добавьте свою.")
        if name:
            cleaned["name"] = self.preset_names.get(name.casefold(), name)
        return cleaned


class BaseProjectRoleFormSet(BaseFormSet):
    def __init__(self, *args, **kwargs):
        self.role_presets = list(list_predefined_role_names())
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        return {**super().get_form_kwargs(index), "role_presets": self.role_presets}

    @classmethod
    def get_default_prefix(cls):
        return "roles"

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        names = set()
        for form in self.forms:
            if not form.cleaned_data:
                continue
            name = form.cleaned_data["name"].casefold()
            if name in names:
                raise ValidationError("Названия ролей внутри проекта не должны повторяться.")
            names.add(name)


ProjectRoleFormSet = formset_factory(
    ProjectRoleForm, formset=BaseProjectRoleFormSet,
    extra=0, min_num=1, validate_min=True,
)
