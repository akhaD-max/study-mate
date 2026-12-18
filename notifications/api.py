"""Форматы двух JSON-операций центра уведомлений."""

from datetime import UTC, datetime
from uuid import UUID

from django.http import JsonResponse
from django.utils.cache import patch_vary_headers

from .targets import target_urls

PAGE_SIZE = 50
ERRORS = {
    400: ("invalid_request", "Некорректный запрос."),
    401: ("authentication_required", "Войдите в аккаунт."),
    403: ("csrf_failed", "Не удалось подтвердить запрос. Обновите страницу."),
    404: ("not_found", "Уведомление не найдено."),
    405: ("method_not_allowed", "Метод не поддерживается."),
    500: ("internal_error", "Не удалось обработать запрос."),
}


def private_json(data, *, status=200):
    response = JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})
    response["Cache-Control"] = "private, no-store"
    patch_vary_headers(response, ["Cookie"])
    return response


def api_error(status, *, allow=None):
    code, message = ERRORS[status]
    response = private_json({"error": {"code": code, "message": message}}, status=status)
    if allow:
        response["Allow"] = allow
    return response


def timestamp(value):
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def parse_page_request(request):
    if request.body:
        raise ValueError("Запрос списка должен быть без тела.")
    return parse_cursor(request.GET)


def validate_read_request(request):
    if request.body or request.GET:
        raise ValueError("Прочтение не принимает параметры или тело.")


def parse_cursor(params):
    """Вызывается с request.GET. Любое отклонение от канонической пары даёт ValueError."""
    if not params:
        return None
    if set(params) != {"beforeCreatedAt", "beforeId"} or any(
        len(params.getlist(key)) != 1 for key in params
    ):
        raise ValueError("Ожидается одна пара параметров курсора.")
    raw_date, raw_id = params["beforeCreatedAt"], params["beforeId"]
    created_at = datetime.strptime(raw_date, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    identifier = UUID(raw_id)
    if timestamp(created_at) != raw_date or str(identifier) != raw_id:
        raise ValueError("Некорректный формат курсора.")
    return created_at, identifier


def list_response(*, user, items, unread_count):
    """Селектор должен ограничить страницу и счётчик одним получателем."""
    if not user.is_authenticated or user.pk is None:
        return api_error(401)
    items = list(items)
    if len(items) > PAGE_SIZE:
        raise ValueError("Превышен размер страницы уведомлений.")
    if any(item.recipient_id != user.pk for item in items):
        raise ValueError("В списке есть чужие уведомления.")
    urls = target_urls(user=user, items=items)
    result = []
    for item in items:
        url = urls.get((item.type, item.project_id, item.target_id))
        result.append({
            "id": str(item.pk),
            "type": item.type,
            "projectId": str(item.project_id),
            "projectTitle": item.project.title if url else None,
            "targetId": str(item.target_id),
            "message": item.message,
            "createdAt": timestamp(item.created_at),
            "readAt": timestamp(item.read_at) if item.read_at else None,
            "targetUrl": url,
        })
    return private_json({"items": result, "unreadCount": unread_count})


def read_response(*, notification_id, read_at):
    return private_json({"id": str(notification_id), "readAt": timestamp(read_at)})
