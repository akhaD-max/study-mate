"""Проверки метода и сессии для JSON API до проверки CSRF."""

import logging

from django.utils.deprecation import MiddlewareMixin
from django.views.csrf import csrf_failure as django_csrf_failure

from .api import api_error

METHODS = {"notifications:list": "GET", "notifications:read": "PATCH"}
logger = logging.getLogger(__name__)


class NotificationApiMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        # К моменту process_view AuthenticationMiddleware уже установил request.user.
        name = request.resolver_match.view_name
        if name == "notifications:invalid":
            return api_error(404)
        method = METHODS.get(name)
        if method is None:
            return None
        if request.method != method:
            return api_error(405, allow=method)
        if not request.user.is_authenticated:
            return api_error(401)
        return None

    def process_exception(self, request, exception):
        if request.resolver_match.view_name in METHODS:
            logger.exception("Ошибка API уведомлений")
            return api_error(500)
        return None


def csrf_failure(request, reason=""):
    match = request.resolver_match
    if match and match.view_name == "notifications:read":
        return api_error(403)
    return django_csrf_failure(request, reason=reason)
