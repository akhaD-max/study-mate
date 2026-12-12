from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.http import HttpResponseBadRequest
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from projects.selectors import get_team_project
from .forms import TaskForm
from .models import Task


def owner_project(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    if project.author_id != request.user.pk:
        raise PermissionDenied
    return project


def board_redirect(project):
    return redirect(f"{reverse('projects:team', args=[project.pk])}?tab=tasks")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def create(request, project_id):
    project = owner_project(request, project_id)
    form = TaskForm(request.POST if request.method == "POST" else None, project=project)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.project = project
        task.creator = request.user
        task.save()
        return board_redirect(project)
    return render(request, "tasks/form.html", {"project": project, "form": form})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def edit(request, project_id, task_id):
    project = owner_project(request, project_id)
    task = get_object_or_404(Task, pk=task_id, project=project)
    form = TaskForm(request.POST if request.method == "POST" else None, instance=task, project=project)
    if request.method == "POST" and form.is_valid():
        form.save()
        return board_redirect(project)
    return render(request, "tasks/form.html", {"project": project, "form": form, "task": task})


@never_cache
@login_required
@require_POST
def move(request, project_id, task_id):
    project = get_team_project(project_id=project_id, user=request.user)
    task = get_object_or_404(Task.objects.select_related("assignee"), pk=task_id, project=project)
    if project.author_id != request.user.pk and (not task.assignee_id or task.assignee.user_id != request.user.pk):
        raise PermissionDenied
    status = request.POST.get("status")
    if status not in Task.Status.values:
        return HttpResponseBadRequest("Недопустимый статус")
    task.status = status
    task.save(update_fields=["status"])
    return board_redirect(project)


@never_cache
@login_required
@require_POST
def delete(request, project_id, task_id):
    project = owner_project(request, project_id)
    task = get_object_or_404(Task, pk=task_id, project=project)
    task.delete()
    return board_redirect(project)
