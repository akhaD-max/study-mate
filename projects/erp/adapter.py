"""Сопоставление (маппинг) полей ERP с согласованным контрактом карточки проекта.

Контракт описан в ``docs/contracts.md`` (US-05 «Подача заявки», вид данных
карточки): ``id``, ``title``, ``description``, ``status``, ``category``,
``author``, ``roles``, ``can_apply``. Адаптер переносит поля **уровня проекта**;
роли, заявки и занятость мест остаются локальными (см. ``docs/erp-adapter.md``).

Важно. Точная схема ERP в репозитории не зафиксирована: согласованный
контракт полей ERP ↔ StudyMate ещё должен быть утверждён владельцем ERP.
Поэтому имена полей и статусов ниже — документированные **допущения** на
момент реализации. Они собраны в константы ``ERP_FIELDS`` и ``ERP_STATUS_MAP``,
чтобы адаптация к реальной схеме сводилась к правке этих констант.
Модуль намеренно не импортирует Django: он пригоден для unit-тестов
и для переноса в отдельный сервис без изменений.
"""

import uuid
from dataclasses import dataclass

from .exceptions import ERPMappingError

# Имя поля контракта -> ключ в JSON-полезной нагрузке ERP.
# Это единственное место, которое нужно поправить под реальную ERP.
ERP_FIELDS = {
    "external_id": "externalId",
    "title": "name",
    "description": "description",
    "status": "status",
    "category_name": "direction",
    "author_email": "leaderEmail",
}

# Нормализованный ключ статуса ERP (strip().upper()) -> значение контракта.
ERP_STATUS_MAP = {
    "OPEN": "open",
    "RECRUITING": "open",
    "IN_PROGRESS": "in_progress",
    "INWORK": "in_progress",
    "COMPLETED": "completed",
    "DONE": "completed",
    "CANCELLED": "cancelled",
    "CANCELED": "cancelled",
}

STUDYMATE_STATUSES = frozenset({"open", "in_progress", "completed", "cancelled"})

# Граница на описание: форма создания StudyMate ограничивает Project.description
# 5000 символами; тот же предел используется как защитная граница контракта.
# Превышение — ошибка маппинга, а не молчаливое обрезание.
MAX_DESCRIPTION_LENGTH = 5000


@dataclass(frozen=True)
class ERPProjectInfo:
    """Запись проекта в терминах согласованного контракта карточки (US-05)."""

    description: str
    title: str | None = None
    status: str | None = None
    category_name: str | None = None
    author_email: str | None = None
    external_id: uuid.UUID | None = None
    source: str = "erp"


def _required_str(payload: dict, field: str, *, max_length: int, label: str) -> str:
    key = ERP_FIELDS[field]
    value = payload.get(key)
    if value is None:
        if key not in payload:
            raise ERPMappingError(f"В ответе ERP отсутствует обязательное поле {key!r} ({label}).")
        raise ERPMappingError(f"Поле {key!r} ({label}) не может быть null.")
    if not isinstance(value, str):
        raise ERPMappingError(
            f"Поле {key!r} ({label}) должно быть строкой, получено {type(value).__name__}."
        )
    value = value.strip()
    if len(value) > max_length:
        raise ERPMappingError(
            f"Поле {key!r} ({label}) длиннее контракта: {len(value)} > {max_length} символов."
        )
    return value


def _optional_str(payload: dict, field: str, *, label: str) -> str | None:
    """Необязательное строковое поле: проверяется только тип, без ограничения длины.

    Длина выходных полей (кроме description) контрактом карточки не ограничивается;
    переносим значение как есть, не обрезая молча.
    """
    key = ERP_FIELDS[field]
    if key not in payload or payload[key] is None:
        return None
    value = payload[key]
    if not isinstance(value, str):
        raise ERPMappingError(
            f"Поле {key!r} ({label}) должно быть строкой, получено {type(value).__name__}."
        )
    return value.strip() or None


def _map_status(payload: dict) -> str | None:
    key = ERP_FIELDS["status"]
    if key not in payload or payload[key] is None:
        return None
    value = payload[key]
    if not isinstance(value, str):
        raise ERPMappingError(
            f"Поле {key!r} (статус) должно быть строкой, получено {type(value).__name__}."
        )
    normalized = value.strip().upper()
    if not normalized:
        return None
    mapped = ERP_STATUS_MAP.get(normalized)
    if mapped is None:
        raise ERPMappingError(f"Неизвестный статус ERP {value!r}; ожидается один из {sorted(ERP_STATUS_MAP)}.")
    return mapped


def _map_external_id(payload: dict, project_id) -> uuid.UUID | None:
    key = ERP_FIELDS["external_id"]
    if key not in payload or payload[key] is None:
        # Поле необязательное: часть выгрузок ERP может его не отдавать.
        # Сверка выполняется, когда поле присутствует.
        return None
    value = payload[key]
    if not isinstance(value, str):
        raise ERPMappingError(
            f"Поле {key!r} (идентификатор проекта) должно быть строкой UUID, "
            f"получено {type(value).__name__}."
        )
    try:
        parsed = uuid.UUID(value.strip())
    except (ValueError, AttributeError, TypeError) as error:
        raise ERPMappingError(f"Поле {key!r} (идентификатор проекта) не является UUID: {value!r}.") from error
    if project_id is not None and parsed != uuid.UUID(str(project_id)):
        raise ERPMappingError(
            f"ERP вернула проект {parsed}, запрошен {project_id}; подмена проекта недопустима."
        )
    return parsed


def map_project_payload(payload, *, project_id=None) -> ERPProjectInfo:
    """Преобразовать JSON-ответ ERP в запись контракта карточки проекта.

    Строго валидируется поле ``description`` — именно его перенос
    гарантирует задача. Остальные поля проверяются при наличии:
    ошибочный тип — тоже нарушение контракта (``ERPMappingError``).
    Длинные значения не обрезаются молча, а отклоняются.
    """
    if not isinstance(payload, dict):
        raise ERPMappingError(
            f"Ожидался JSON-объект с полями проекта, получено {type(payload).__name__}."
        )
    return ERPProjectInfo(
        description=_required_str(
            payload, "description", max_length=MAX_DESCRIPTION_LENGTH, label="описание проекта"
        ),
        title=_optional_str(payload, "title", label="название"),
        status=_map_status(payload),
        category_name=_optional_str(payload, "category_name", label="направление"),
        author_email=_optional_str(payload, "author_email", label="e-mail руководителя"),
        external_id=_map_external_id(payload, project_id),
    )
