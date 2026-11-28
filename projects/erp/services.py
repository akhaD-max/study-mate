"""Read-сценарии адаптера ERP для страницы проекта.

Страница «Информация о проекте» (``/projects/<project_id>/``) работает так:

1. ERP-интеграция выключена (нет ``ERP_API_BASE_URL``) → показывается
   локальное описание из БД, источник ``local``.
2. ERP настроена и отвечает → показывается описание из ERP, источник ``erp``.
3. ERP настроена, но недоступна или нарушила контракт → показывается
   локальное описание из БД, источник ``local``, причина пишется в лог.
   Пустая строка описания из ERP — валидный ответ и не подменяется локальной.
"""

import logging

from .adapter import ERPProjectInfo, map_project_payload
from .client import ERPClient
from .exceptions import ERPError

logger = logging.getLogger(__name__)


def get_erp_project_info(project_id) -> ERPProjectInfo:
    """Прочитать и сопоставить запись проекта из ERP.

    Raises:
        ERPNotConfiguredError: интеграция выключена (нет ERP_API_BASE_URL).
        ERPUnavailableError / ERPResponseError / ERPMappingError: сбой ERP.
    """
    client = ERPClient.from_env()
    payload = client.fetch_project(project_id)
    return map_project_payload(payload, project_id=project_id)


def resolve_project_description(project) -> tuple[str, str]:
    """Вернуть ``(description, source)`` для страницы проекта.

    ``project`` — duck-typed объект с ``pk`` и ``description``
    (Django-модель не импортируется, чтобы модуль оставался тестируемым
    вне БД). ``source``: ``'erp'`` | ``'local'``.
    """
    local_description = getattr(project, "description", "") or ""
    if not ERPClient.is_configured():
        return local_description, "local"
    try:
        info = get_erp_project_info(project.pk)
    except ERPError as error:
        logger.warning(
            "ERP: не удалось прочитать описание проекта %s (%s); "
            "используется локальное описание.",
            getattr(project, "pk", "?"),
            error,
        )
        return local_description, "local"
    return info.description, "erp"
