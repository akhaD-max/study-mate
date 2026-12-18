from django.contrib.auth.decorators import login_required
from django.core.exceptions import SuspiciousOperation
from django.db import connection, transaction
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .api import (
    api_error,
    list_response,
    parse_page_request,
    read_response,
    validate_read_request,
)
from .selectors import notification_page
from .services import mark_read


def index(request):
    try:
        cursor = parse_page_request(request)
    except (ValueError, SuspiciousOperation):
        return api_error(400)
    # Список, счётчик и права на цели должны видеть один снимок PostgreSQL.
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost:
            with connection.cursor() as db:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        items, count = notification_page(user=request.user, cursor=cursor)
        return list_response(user=request.user, items=items, unread_count=count)


def read(request, id):
    try:
        validate_read_request(request)
    except (ValueError, SuspiciousOperation):
        return api_error(400)
    read_at = mark_read(user=request.user, notification_id=id)
    if read_at is None:
        return api_error(404)
    return read_response(notification_id=id, read_at=read_at)


def invalid(request):
    return api_error(404)


@never_cache
@login_required
@require_GET
def center(request):
    return render(request, "notifications/center.html")
