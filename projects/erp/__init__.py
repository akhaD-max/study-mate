"""Адаптер чтения данных из ERP для информационной страницы проекта.

Слой между ERP (внешняя система, HTTP JSON) и согласованным контрактом
карточки проекта (``docs/contracts.md``, US-05). Маппинг полей — в
``adapter``, транспорт — в ``client``, сценарии для страницы — в ``services``.
Пакет не зависит от Django и пригоден для unit-тестирования без БД.
"""

from .adapter import ERP_FIELDS, ERP_STATUS_MAP, ERPProjectInfo, map_project_payload
from .client import ERPClient
from .exceptions import (
    ERPError,
    ERPMappingError,
    ERPNotConfiguredError,
    ERPResponseError,
    ERPUnavailableError,
)
from .services import get_erp_project_info, resolve_project_description

__all__ = [
    "ERP_FIELDS",
    "ERP_STATUS_MAP",
    "ERPClient",
    "ERPError",
    "ERPMappingError",
    "ERPNotConfiguredError",
    "ERPProjectInfo",
    "ERPResponseError",
    "ERPUnavailableError",
    "get_erp_project_info",
    "map_project_payload",
    "resolve_project_description",
]
