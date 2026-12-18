from django.shortcuts import get_object_or_404

from .models import Task


def list_project_tasks(project_id):
    return (
        Task.objects.filter(project_id=project_id)
        .select_related("assignee__user", "assignee__role", "creator")
        .order_by("-created_at", "id")
    )


def get_project_task(*, project_id, task_id, for_update=False):
    tasks = Task.objects.all()
    if for_update:
        tasks = tasks.select_for_update()
    return get_object_or_404(tasks, pk=task_id, project_id=project_id)
