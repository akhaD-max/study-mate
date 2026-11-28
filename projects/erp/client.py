"""HTTP-клиент ERP (только чтение).

Только стандартная библиотека (``urllib``): новых зависимостей проекту не
добавляется (AGENTS.md). Клиент делает один GET-запрос без повторов —
таймаут и обработка сбоев на стороне вызывающего кода.

Параметры читаются из окружения (settings.py не трогаем, чтобы интеграция
оставалась самодостаточной и выключенной по умолчанию):

- ``ERP_API_BASE_URL`` — базовый адрес ERP, например ``https://erp.example.local/api``.
  Пустой — интеграция отключена, страница проекта работает на локальных данных.
- ``ERP_API_TOKEN`` — необязательный Bearer-токен (секрет, в логи не попадает).
- ``ERP_API_TIMEOUT`` — таймаут в секундах, 0.5..30, по умолчанию 5.
- ``ERP_PROJECT_PATH`` — шаблон пути записи проекта, по умолчанию
  ``/projects/{project_id}``; ``{project_id}`` обязателен.
"""

import json
import os
from urllib import error, request
from urllib.parse import quote

from .exceptions import (
    ERPNotConfiguredError,
    ERPResponseError,
    ERPUnavailableError,
)

DEFAULT_TIMEOUT_SECONDS = 5.0
MIN_TIMEOUT_SECONDS = 0.5
MAX_TIMEOUT_SECONDS = 30.0
DEFAULT_PATH_TEMPLATE = "/projects/{project_id}"


class ERPClient:
    """Чтение записи проекта из ERP по HTTP JSON."""

    def __init__(self, base_url, *, token="", timeout=DEFAULT_TIMEOUT_SECONDS,
                 path_template=DEFAULT_PATH_TEMPLATE):
        base = (base_url or "").strip().rstrip("/")
        if not base:
            raise ERPNotConfiguredError(
                "Не задан ERP_API_BASE_URL: ERP-интеграция отключена."
            )
        if not base.startswith(("http://", "https://")):
            raise ERPNotConfiguredError(
                "ERP_API_BASE_URL должен начинаться с http:// или https://."
            )
        try:
            timeout = float(timeout)
        except (TypeError, ValueError) as error:
            raise ERPNotConfiguredError(
                f"ERP_API_TIMEOUT должен быть числом секунд, получено {timeout!r}."
            ) from error
        if not MIN_TIMEOUT_SECONDS <= timeout <= MAX_TIMEOUT_SECONDS:
            raise ERPNotConfiguredError(
                f"ERP_API_TIMEOUT вне допустимого диапазона "
                f"{MIN_TIMEOUT_SECONDS}..{MAX_TIMEOUT_SECONDS}: {timeout}."
            )
        template = (path_template or "").strip()
        if "{project_id}" not in template:
            raise ERPNotConfiguredError(
                "ERP_PROJECT_PATH должен содержать плейсхолдер {project_id}."
            )
        self.base_url = base
        self.token = (token or "").strip()
        self.timeout = timeout
        self.path_template = template

    @classmethod
    def from_env(cls) -> "ERPClient":
        return cls(
            os.environ.get("ERP_API_BASE_URL", ""),
            token=os.environ.get("ERP_API_TOKEN", ""),
            timeout=os.environ.get("ERP_API_TIMEOUT", DEFAULT_TIMEOUT_SECONDS),
            path_template=os.environ.get("ERP_PROJECT_PATH", DEFAULT_PATH_TEMPLATE),
        )

    @classmethod
    def is_configured(cls) -> bool:
        """True, когда задан ERP_API_BASE_URL (остальные параметры необязательны)."""
        return bool(os.environ.get("ERP_API_BASE_URL", "").strip())

    def _project_url(self, project_id) -> str:
        safe_id = quote(str(project_id), safe="")
        path = self.path_template.format(project_id=safe_id)
        if not path.startswith("/"):
            path = "/" + path
        return f"{self.base_url}{path}"

    def fetch_project(self, project_id) -> dict:
        """GET записи проекта; вернуть распарсенный JSON-объект.

        Raises:
            ERPUnavailableError: сеть, DNS, таймаут, обрыв соединения.
            ERPResponseError: HTTP != 200, не-JSON ответ или JSON не-объект.
        """
        url = self._project_url(project_id)
        headers = {"Accept": "application/json", "User-Agent": "study-mate-erp-adapter"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request_obj = request.Request(url, headers=headers)
        try:
            with request.urlopen(request_obj, timeout=self.timeout) as response:
                raw = response.read()
                status = getattr(response, "status", None) or response.getcode()
        except error.HTTPError as exc:
            # Код и путь безопасны для лога; тело ответа ERP намеренно не логируем целиком.
            raise ERPResponseError(
                f"ERP вернула HTTP {exc.code} по пути {self.path_template!r}."
            ) from exc
        except error.URLError as exc:
            raise ERPUnavailableError(f"ERP недоступна: {exc.reason}.") from exc
        except (TimeoutError, OSError) as exc:
            raise ERPUnavailableError(f"ERP недоступна: {exc}.") from exc
        if status is not None and int(status) != 200:
            raise ERPResponseError(f"ERP вернула HTTP {status}; ожидался 200.")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ERPResponseError("ERP вернула тело, которое не является JSON-объектом.") from exc
        if not isinstance(payload, dict):
            raise ERPResponseError(
                f"ERP вернула JSON типа {type(payload).__name__}; ожидался объект."
            )
        return payload
