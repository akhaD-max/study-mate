from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404

from projects.selectors import get_team_project

from .models import Message

BODY_MAX_LENGTH = 2000
BODY_REQUIRED_ERROR = "Сообщение не может быть пустым."
BODY_MAX_LENGTH_ERROR = "Сообщение длиннее 2000 символов."


def post_message(*, user, project_id, body) -> Message:
    if not user.is_authenticated or user.pk is None:
        raise PermissionDenied("Необходимо войти в аккаунт.")
    try:
        project = get_team_project(project_id=project_id, user=user)
    except (Http404, ValidationError):
        raise PermissionDenied("Чат доступен только команде проекта.") from None

    body = body.strip()
    if not body:
        raise ValidationError(BODY_REQUIRED_ERROR)
    if len(body) > BODY_MAX_LENGTH:
        raise ValidationError(BODY_MAX_LENGTH_ERROR)
    return Message.objects.create(author=user, project=project, body=body)
