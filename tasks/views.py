from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.vary import vary_on_headers

from projects.selectors import get_team_project

from .forms import TaskForm
from .models import Task
from .selectors import get_project_task, list_project_tasks
from .services import (
    CREATE_DENIED,
    EDIT_DENIED,
    InvalidTaskForm,
    available_transitions,
    change_task_status,
    create_task,
    update_task,
)


def _render_board(request, project, *, create_form=None, edit_form=None, alert=None):
    is_leader = project.author_id == request.user.pk
    if is_leader:
        if create_form is None:
            create_form = TaskForm(project=project)
        assignee_field = create_form.fields["assignee"]
        assignee_choices = tuple(choice for choice in assignee_field.choices)
        assignee_field.choices = assignee_choices

    tasks_by_status = {status: [] for status in Task.Status.values}
    for task in list_project_tasks(project.pk):
        task.allowed_transitions = available_transitions(
            task=task, user=request.user, is_leader=is_leader,
        )
        if is_leader:
            if edit_form is not None and task.pk == edit_form.instance.pk:
                task.edit_form = edit_form
            else:
                task.edit_form = TaskForm(instance=task, project=project)
            task.edit_form.auto_id = f"task-{task.pk}-%s"
            task.edit_form.fields["assignee"].choices = assignee_choices
        tasks_by_status[task.status].append(task)
    template = (
        "tasks/partials/board.html"
        if request.headers.get("HX-Request") == "true"
        else "tasks/page.html"
    )
    return render(request, template, {
        "project": project,
        "columns": [(status, label, tasks_by_status[status]) for status, label in Task.Status.choices],
        "is_leader": is_leader,
        "create_form": create_form,
        "alert": alert,
    })


def _post_success(request, project):
    if request.headers.get("HX-Request") == "true":
        return _render_board(request, project)
    return redirect("tasks:board", project_id=project.pk)


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_GET
def board(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    return _render_board(request, project)


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_POST
def create(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    if project.author_id != request.user.pk:
        raise PermissionDenied(CREATE_DENIED)
    try:
        create_task(user=request.user, project_id=project.pk, data=request.POST)
    except InvalidTaskForm as error:
        return _render_board(request, project, create_form=error.form)
    return _post_success(request, project)


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_POST
def edit(request, project_id, task_id):
    project = get_team_project(project_id=project_id, user=request.user)
    get_project_task(project_id=project.pk, task_id=task_id)
    if project.author_id != request.user.pk:
        raise PermissionDenied(EDIT_DENIED)
    try:
        update_task(user=request.user, project_id=project.pk, task_id=task_id, data=request.POST)
    except InvalidTaskForm as error:
        return _render_board(request, project, edit_form=error.form)
    return _post_success(request, project)


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_POST
def change_status(request, project_id, task_id):
    project = get_team_project(project_id=project_id, user=request.user)
    try:
        change_task_status(
            user=request.user, project_id=project.pk, task_id=task_id,
            new_status=request.POST.get("status"),
        )
    except ValidationError as error:
        return _render_board(request, project, alert=error.messages[0])
    return _post_success(request, project)
