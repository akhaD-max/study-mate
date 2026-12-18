from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404

from notifications.services import notify_assignment
from projects.models import Project
from projects.selectors import get_team_project

from .forms import TaskForm
from .models import Task
from .selectors import get_project_task

Status = Task.Status
TRANSITIONS = {
    Status.TODO: {Status.IN_PROGRESS: "В работу"},
    Status.IN_PROGRESS: {Status.TODO: "В очередь", Status.DONE: "Готово"},
    Status.DONE: {Status.IN_PROGRESS: "Вернуть в работу"},
}
CREATE_DENIED = "Создавать задачи может только руководитель проекта."
EDIT_DENIED = "Редактировать задачи может только руководитель проекта."


class InvalidTaskForm(ValidationError):
    def __init__(self, form):
        self.form = form
        super().__init__(form.errors.as_data())


def _lock_team_project(*, user, project_id):
    if not user.is_authenticated or user.pk is None:
        raise PermissionDenied("Необходимо войти в аккаунт.")
    try:
        get_team_project(project_id=project_id, user=user)
        # Выход из команды блокирует проект перед удалением членства и снятием назначений.
        Project.objects.select_for_update().get(pk=project_id)
        return get_team_project(project_id=project_id, user=user)
    except (Http404, Project.DoesNotExist, ValidationError):
        raise PermissionDenied("Задачи доступны только команде проекта.") from None


def _validate_form(form):
    if not form.is_valid():
        raise InvalidTaskForm(form)


def _validate_transition(*, task, user, is_leader, new_status):
    if not is_leader and (task.assignee_id is None or task.assignee.user_id != user.pk):
        raise PermissionDenied("Сменить статус может только руководитель или исполнитель задачи.")
    if new_status not in Status.values:
        raise ValidationError("Неизвестный статус.")
    if new_status == task.status:
        raise ValidationError("Статус не изменился.")
    if new_status not in TRANSITIONS[task.status]:
        raise ValidationError("Такой переход недопустим.")
    if task.status == Status.DONE and not is_leader:
        raise PermissionDenied("Вернуть задачу из «Готово» может только руководитель.")
    if new_status == Status.IN_PROGRESS and task.assignee_id is None:
        raise ValidationError("Сначала назначьте исполнителя.")


def available_transitions(*, task, user, is_leader):
    transitions = []
    for status, label in TRANSITIONS[task.status].items():
        try:
            _validate_transition(task=task, user=user, is_leader=is_leader, new_status=status)
        except (PermissionDenied, ValidationError):
            continue
        transitions.append((status, label))
    return transitions


@transaction.atomic
def create_task(*, user, project_id, data) -> Task:
    project = _lock_team_project(user=user, project_id=project_id)
    if project.author_id != user.pk:
        raise PermissionDenied(CREATE_DENIED)
    form = TaskForm(data, project=project)
    _validate_form(form)
    task = Task.objects.create(
        project=project, creator=user, status=Status.TODO, **form.cleaned_data,
    )
    notify_assignment(task, previous_user_id=None)
    return task


@transaction.atomic
def update_task(*, user, project_id, task_id, data) -> Task:
    project = _lock_team_project(user=user, project_id=project_id)
    task = get_project_task(project_id=project.pk, task_id=task_id, for_update=True)
    if project.author_id != user.pk:
        raise PermissionDenied(EDIT_DENIED)
    task.project = project
    previous_user_id = task.assignee.user_id if task.assignee_id else None
    form = TaskForm(data, instance=task, project=project)
    _validate_form(form)
    task = form.save()
    notify_assignment(task, previous_user_id=previous_user_id)
    return task


@transaction.atomic
def change_task_status(*, user, project_id, task_id, new_status) -> Task:
    project = _lock_team_project(user=user, project_id=project_id)
    task = get_project_task(project_id=project.pk, task_id=task_id, for_update=True)
    _validate_transition(
        task=task, user=user, is_leader=project.author_id == user.pk, new_status=new_status,
    )
    task.status = new_status
    task.save(update_fields=["status"])
    return task
