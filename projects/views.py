import re

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.forms.utils import ErrorDict, ErrorList
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from django.views.decorators.vary import vary_on_headers

from applications.forms import ApplicationForm
from applications.models import Application
from applications.services import application_block_reason
from tasks.models import Task

from .erp.services import resolve_project_description
from .forms import (
    CatalogFilterForm,
    ProjectCreateForm,
    ProjectRoleFormSet,
    RoleSkillsForm,
)
from .models import Category, Project, ProjectMember
from .selectors import (
    catalog_projects,
    get_project,
    get_team_project,
    list_catalog_role_names,
    list_predefined_role_names,
    list_roles,
)
from .services import create_project, get_role_for_skill_edit, update_role_skills


def plural_ru(number, one, few, many):
    """Русское плюральное окончание для целых чисел."""
    mod10 = number % 10
    mod100 = number % 100
    if mod10 == 1 and mod100 != 11:
        return one
    if 2 <= mod10 <= 4 and not 12 <= mod100 <= 14:
        return few
    return many


def detail_context(user, project_id, form=None):
    project = get_project(project_id)
    # Описание проекта может приходить из ERP (если интеграция включена);
    # роли, заявки и занятость мест остаются локальными данными.
    project_description, description_source = resolve_project_description(project)
    roles = list(list_roles(project_id).prefetch_related("required_skills"))
    reason = application_block_reason(project, user.pk)
    if not reason and not any(r.is_available for r in roles):
        reason = "Нет доступных ролей."
    members = list(
        project.memberships.exclude(user_id=project.author_id)
        .select_related("user", "role")
        .order_by("joined_at", "pk")
    )
    team_count = len(members) + 1
    # Имена и роли передаём только для показа внутри карточки владельцем/участником:
    # контракт запрещает раскрывать состав посторонним (см. contracts.md, 901).
    team_roster = []
    if project.author_id == user.pk or any(member.user_id == user.pk for member in members):
        def roster_entry(user_id, full_name, role_label):
            parts = [part for part in (full_name or "").split() if part]
            initials = "".join(part[0] for part in parts[:2]).upper() or "—"
            return {
                "user_id": user_id,
                "full_name": full_name or "Участник",
                "role_label": role_label,
                "initials": initials,
            }

        team_roster = [
            roster_entry(project.author_id, project.author.get_full_name(), "Автор проекта"),
            *(
                roster_entry(member.user_id, member.user.get_full_name(), member.role.name)
                for member in members
            ),
        ]
    available_roles = [role for role in roles if role.is_available]
    for role in roles:
        role.free_places_label = (
            f"{role.free_places} "
            + plural_ru(role.free_places, "свободное место", "свободных места", "свободных мест")
        )
    default_form = None
    if form is None:
        # Первая доступная роль предвыбрана, как в макете отклика.
        default_form = ApplicationForm(
            roles=roles,
            initial={"projectRoleId": str(available_roles[0].id)} if available_roles else {},
        )
    return {
        "project": project, "roles": roles,
        "project_description": project_description,
        "description_source": description_source,
        "form": form if form is not None else default_form,
        "can_apply": not reason, "application_block_reason": reason,
        "team_count": team_count,
        "team_label": f"Команда · {team_count} "
        + plural_ru(team_count, "участник", "участника", "участников"),
        "team_roster": team_roster,
        "free_places_total": sum(role.free_places for role in roles),
        "open_roles_count": len(available_roles),
        "recruitment_open": project.status == Project.Status.OPEN and bool(available_roles),
        "is_owner": project.author_id == user.pk,
        "is_member": any(member.user_id == user.pk for member in members),
    }


def catalog_href(params, catalog_url=None):
    """Ссылка на каталог с параметрами без пустых значений и без page.

    page не переносится намеренно: изменение условий начинает выдачу с первой
    страницы. Пустые значения не отправляем, чтобы URL оставался коротким.
    """
    catalog_url = catalog_url or reverse("projects:catalog")
    query = urlencode([(name, value) for name, value in params.items() if value])
    return f"{catalog_url}?{query}" if query else catalog_url


@require_GET
@vary_on_headers("HX-Request", "HX-History-Restore-Request")
def catalog(request):
    """HTTP-запрос → валидация → выборка БД → страница или HTMX-фрагмент."""
    form = CatalogFilterForm(request.GET)
    valid = form.is_valid()
    values = form.cleaned_data
    # На ошибочном запросе не выдаём список как будто поиск завершился успешно.
    projects = catalog_projects(
        q=values["q"], direction=values["direction"], role=values["role"],
        open_only=values["open_only"], sort=values["sort"],
    ) if valid else []
    page = Paginator(projects, 12).get_page(request.GET.get("page"))
    # Роли уже загружены через Prefetch: бейдж не создаёт запрос на карточку.
    for project in page:
        project.recruitment_open = project.status == Project.Status.OPEN and any(
            role.free_places > 0 for role in project.catalog_roles
        )
    categories = list(Category.objects.all())
    role_names = list(list_catalog_role_names())
    predefined_roles = list(list_predefined_role_names())
    predefined_keys = {name.casefold() for name in predefined_roles}
    custom_role_names = [name for name in role_names if name.casefold() not in predefined_keys]
    show_custom_roles = values.get("custom_roles", request.GET.get("custom_roles") == "true")
    # Успешные поля показываем нормализованными; ошибочный ввод сохраняем,
    # чтобы пользователь мог исправить его, а не набирать условия заново.
    selected_direction = values.get("direction", form["direction"].value()) or ""
    selected_role = values.get("role", form["role"].value()) or ""
    search_query = values.get("q", form["q"].value()) or ""
    # Радиокнопки не умеют показывать невалидный ввод, поэтому при ошибке
    # сохраняем выбор по сырому значению: повтор open_only=false не должен
    # молча переключать интерфейс на «Только с открытым набором».
    raw_open_only = request.GET.get("open_only")
    selected_open_only = values.get(
        "open_only", raw_open_only != "false" if raw_open_only is not None else True
    )
    # «Нет данных» и «нет совпадений» различаются только смысловыми условиями:
    # page, sort и неизвестные параметры не превращают пустую базу в пустую выдачу.
    has_filters = bool(search_query or selected_direction or selected_role) or (
        raw_open_only == "false"
    )
    sort_value = values.get("sort", "newest")
    selected_category = next(
        (category for category in categories if category.slug == selected_direction),
        None,
    )
    sort_labels = {
        "newest": "Сначала новые",
        "oldest": "Сначала старые",
        "members": "Больше участников",
        "fewer_members": "Меньше участников",
    }
    # Только непустые условия попадают в ссылки: «?q=&role=» не нужен.
    current_params = {
        "q": search_query,
        "direction": selected_direction,
        "role": selected_role,
        "custom_roles": "true" if show_custom_roles else "",
        "open_only": "" if selected_open_only else "false",
        "sort": "" if sort_value == "newest" else sort_value,
    }
    # Выбранные условия видны чипами под строкой поиска. Обычный чип снимает
    # только своё условие и сохраняет остальные. Состояние набора показывается
    # всегда, как фильтр по умолчанию, и переключается между «открыт» и «все».
    direction_label = selected_category.name if selected_category else selected_direction
    chip_specs = (
        ("q", "Поиск", search_query),
        ("direction", "Направление", direction_label),
        ("role", "Роль", selected_role),
        ("open_only", "Набор", "Открыт" if selected_open_only else "Все проекты"),
        ("sort", "Сортировка", sort_labels.get(sort_value, "")),
    )
    active_filters = []
    for key, label, value_label in chip_specs:
        rest = {name: value for name, value in current_params.items() if name != key}
        if key == "open_only":
            # Клик по чипу переключает режим: иначе фильтр остался бы прежним.
            rest["open_only"] = "" if selected_open_only else "false"
            action = (
                "Показать все проекты вместо «Набор: Открыт»"
                if selected_open_only
                else "Вернуть только проекты с открытым набором"
            )
        else:
            if not current_params[key]:
                continue
            action = f"Убрать условие: {label} — {value_label}"
        active_filters.append({
            "key": key,
            "label": label,
            "value": value_label,
            "is_default": key == "open_only" and selected_open_only,
            "action": action,
            "remove_url": catalog_href(rest),
        })
    context = {
        "filter_form": form,
        "filter_errors": form.errors,
        "projects": page,
        "page_obj": page,
        "project_count": page.paginator.count,
        "categories": categories,
        "role_names": role_names,
        "predefined_role_names": predefined_roles,
        "custom_role_names": custom_role_names,
        "show_custom_roles": show_custom_roles,
        "selected_custom_role": selected_role.casefold() in {
            name.casefold() for name in custom_role_names
        },
        "active_filters": active_filters,
        "reset_url": catalog_href({}),
        "selected_direction": selected_direction,
        "selected_role": selected_role,
        "unknown_direction": selected_direction and not any(
            category.slug == selected_direction for category in categories
        ),
        "unknown_role": selected_role and not any(
            name.casefold() == selected_role.casefold() for name in [*role_names, *predefined_roles]
        ),
        "search_query": search_query,
        "sort": values.get("sort", "newest"),
        "open_only": selected_open_only,
        "has_filters": has_filters,
    }
    template = "projects/catalog.html"
    if (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    ):
        template = "projects/partials/catalog_content.html"
    return render(request, template, context, status=200 if valid else 400)



@login_required
@require_http_methods(["GET", "POST"])
def create(request):
    data = request.POST if request.method == "POST" else None
    action = request.POST.get("action", "") if data is not None else ""
    adding_role = action == "add_role"
    switching_role = re.fullmatch(r"role_(custom|standard):(\d{1,4})", action)
    updating_roles = adding_role or switching_role is not None
    if updating_roles:
        data = data.copy()
        try:
            total = int(data.get("roles-TOTAL_FORMS", 0))
        except (TypeError, ValueError):
            total = 0
        if adding_role:
            data["roles-TOTAL_FORMS"] = str(min(max(total, 0) + 1, 1000))
        elif 0 <= int(switching_role[2]) < min(total, 1000):
            data[f"roles-{int(switching_role[2])}-role_source"] = switching_role[1]
    form = ProjectCreateForm(data)
    role_formset = ProjectRoleFormSet(data)
    if updating_roles:
        # Это редактирование черновика: ошибки показываем только при публикации.
        # Формы остаются bound, поэтому все введённые значения сохраняются.
        form._errors = ErrorDict()
        role_formset._errors = []
        role_formset._non_form_errors = ErrorList()
        for role_form in role_formset:
            role_form._errors = ErrorDict()
    if request.method == "POST" and not updating_roles:
        valid_form = form.is_valid()
        valid_roles = role_formset.is_valid()
        if valid_form and valid_roles:
            try:
                project = create_project(
                    author=request.user,
                    title=form.cleaned_data["title"],
                    description=form.cleaned_data["description"],
                    category_id=form.cleaned_data["category_id"].pk,
                    roles=[role.cleaned_data for role in role_formset if role.cleaned_data],
                )
            except ValidationError as error:
                if hasattr(error, "error_dict"):
                    for field, errors in error.error_dict.items():
                        form.add_error(field if field in form.fields else None, errors)
                else:
                    form.add_error(None, error)
            else:
                return redirect("projects:detail", project_id=project.pk)
    context = {"form": form, "role_formset": role_formset}
    template = "projects/create.html"
    if updating_roles and request.headers.get("HX-Request") == "true":
        # HTMX заменяет только набор ролей, не перерисовывая страницу целиком.
        template = "projects/partials/role_formset.html"
    return render(request, template, context)


@login_required
@require_http_methods(["GET", "POST"])
def edit_role_skills(request, project_id, role_id):
    identifiers = {"author": request.user, "project_id": project_id, "role_id": role_id}
    if request.method == "POST":
        project, role, form = update_role_skills(data=request.POST, **identifiers)
        if form.is_valid():
            return redirect("projects:detail", project_id=project.pk)
    else:
        project, role = get_role_for_skill_edit(**identifiers)
        form = RoleSkillsForm(role=role)
    return render(request, "projects/role_skills_edit.html", {
        "project": project, "role": role, "form": form,
    })


@login_required
@require_GET
def mine(request):
    base = (
        Project.objects.filter(
            Q(author=request.user) | Q(memberships__user=request.user),
        )
        .select_related("author", "category")
        .distinct()
        .order_by("-created_at", "pk")
        .prefetch_related(Prefetch(
            "memberships",
            queryset=ProjectMember.objects.filter(user=request.user).select_related("role"),
            to_attr="my_membership",
        ))
    )
    # «Мои» небольшая выборка: счётчики считаем простыми запросами к одной и той же базе.
    raw_status = request.GET.get("status", "all")
    valid_statuses = {"all", *(value for value, _label in Project.Status.choices)}
    status = raw_status if raw_status in valid_statuses else "all"
    counts = {"all": base.count()}
    for value, _label in Project.Status.choices:
        counts[value] = base.filter(status=value).count()
    source = base if status == "all" else base.filter(status=status)
    projects = list(source)
    pending_map = dict(
        Application.objects.filter(
            project__in=projects, status=Application.Status.PENDING,
        ).values_list("project_id").annotate(total=Count("id")),
    )
    for project in projects:
        project.pending_count = pending_map.get(project.pk, 0)
    return render(request, "projects/mine.html", {
        "projects": projects,
        "counts": counts,
        "active_status": status,
        "filter_active": status != "all",
    })


@login_required
@require_GET
def detail(request, project_id):
    return render(request, "projects/detail.html", detail_context(request.user, project_id))


@never_cache
@login_required
@require_GET
def team(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    members = list(
        project.memberships.exclude(user_id=project.author_id)
        .select_related("user", "role").order_by("user__full_name", "pk")
    )
    open_roles = [
        role for role in list_roles(project.pk).prefetch_related("required_skills")
        if role.is_available
    ]
    # Тот же контекст, что и на карточке проекта: hero, описание, теги и состав.
    context = detail_context(request.user, project_id)
    team_count = len(members) + 1
    context.update({
        "members": members,
        "open_roles": open_roles,
        # Подпись «Команда · N участников» — как раньше на странице пространства.
        "team_label": f"{team_count} "
        + plural_ru(team_count, "участник", "участника", "участников"),
        "free_places_total": sum(role.free_places for role in open_roles),
    })
    active_tab = request.GET.get("tab", "about")
    if active_tab not in {"about", "members", "chat", "tasks"}:
        active_tab = "about"
    tasks = project.tasks.select_related("assignee__user")
    columns = []
    for value, label in Task.Status.choices:
        column_tasks = [task for task in tasks if task.status == value]
        for task in column_tasks:
            task.can_move = context["is_owner"] or (
                task.assignee_id and task.assignee.user_id == request.user.pk
            )
        columns.append({"value": value, "label": label, "tasks": column_tasks})
    context.update({"active_tab": active_tab, "task_columns": columns, "task_statuses": Task.Status.choices})
    return render(request, "projects/team.html", context)
