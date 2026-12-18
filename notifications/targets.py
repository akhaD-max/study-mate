"""Доступность целей одной страницы уведомлений на момент выдачи."""

from django.db.models import Q
from django.urls import reverse

from applications.models import Application
from tasks.models import Task

from .events import APPLICATION_DECIDED, APPLICATION_SUBMITTED, TASK_ASSIGNED


def target_urls(*, user, items):
    """Вернуть пути только доступных целей. Ключ включает проект и тип события."""
    if not user.is_authenticated or user.pk is None:
        return {}
    task_ids = set()
    application_ids = set()
    for item in items:
        if item.recipient_id != user.pk:
            continue
        if item.type == TASK_ASSIGNED:
            task_ids.add(item.target_id)
        elif item.type in (APPLICATION_SUBMITTED, APPLICATION_DECIDED):
            application_ids.add(item.target_id)

    urls = {}
    tasks = Task.objects.filter(
        Q(project__author=user) | Q(project__memberships__user=user), pk__in=task_ids,
    ).order_by().values_list("pk", "project_id").distinct()
    for task_id, project_id in tasks:
        board = reverse("tasks:board", kwargs={"project_id": project_id})
        urls[TASK_ASSIGNED, project_id, task_id] = f"{board}#tk-task-{task_id}"

    applications = Application.objects.filter(
        Q(project__author=user) | Q(user=user), pk__in=application_ids,
    ).order_by().values_list("pk", "project_id", "project__author_id", "user_id")
    for application_id, project_id, author_id, applicant_id in applications:
        if user.pk == author_id:
            urls[APPLICATION_SUBMITTED, project_id, application_id] = reverse(
                "applications:incoming", kwargs={"project_id": project_id},
            ) + f"?status=all#application-{application_id}"
        if user.pk == applicant_id:
            urls[APPLICATION_DECIDED, project_id, application_id] = (
                reverse("applications:mine") + f"?status=all#application-{application_id}"
            )
    return urls
