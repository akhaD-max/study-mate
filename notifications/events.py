"""Поля уведомления после успешного перехода внутри транзакции исходного сервиса."""

from applications.models import Application

from .models import Notification

TASK_ASSIGNED = Notification.Type.TASK_ASSIGNED
APPLICATION_SUBMITTED = Notification.Type.APPLICATION_SUBMITTED
APPLICATION_DECIDED = Notification.Type.APPLICATION_DECIDED

DECISIONS = {
    Application.Status.ACCEPTED: "Ваша заявка принята.",
    Application.Status.REJECTED: "Ваша заявка отклонена.",
}


def task_assigned(task, *, previous_user_id):
    """До валидации ModelForm сохранить ID пользователя из заблокированной задачи."""
    member = task.assignee
    if member is None or member.user_id in (previous_user_id, task.project.author_id):
        return None
    if member.project_id != task.project_id:
        raise ValueError("Исполнитель не принадлежит проекту задачи.")
    return {
        "type": TASK_ASSIGNED,
        "recipient_id": member.user_id,
        "project_id": task.project_id,
        "target_id": task.pk,
        "message": "Вам назначена задача.",
    }


def application_event(application, *, previous_status):
    """None в previous_status означает вставку новой заявки."""
    author_id = application.project.author_id
    if application.user_id == author_id:
        return None
    if previous_status is None and application.status == Application.Status.PENDING:
        event_type = APPLICATION_SUBMITTED
        recipient_id = author_id
        message = "Поступила новая заявка в проект."
    elif previous_status == Application.Status.PENDING and application.status in DECISIONS:
        event_type = APPLICATION_DECIDED
        recipient_id = application.user_id
        message = DECISIONS[application.status]
    else:
        return None
    return {
        "type": event_type,
        "recipient_id": recipient_id,
        "project_id": application.project_id,
        "target_id": application.pk,
        "message": message,
    }
