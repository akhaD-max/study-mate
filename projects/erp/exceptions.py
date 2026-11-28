"""Ошибки адаптера ERP.

Все ошибки наследуются от ``ERPError``, чтобы вызывающий код мог одним
``except`` отличить сбой ERP-интеграции от программных ошибок.
Токен и другие секреты в сообщения ошибок не попадают.
"""


class ERPError(Exception):
    """Базовая ошибка чтения данных из ERP."""


class ERPNotConfiguredError(ERPError):
    """ERP не настроена: интеграция отключена или параметры неверны."""


class ERPUnavailableError(ERPError):
    """ERP недоступна: сеть, DNS, таймаут, обрыв соединения."""


class ERPResponseError(ERPError):
    """ERP ответила неожиданным HTTP-статусом или не-JSON телом."""


class ERPMappingError(ERPError):
    """Полезная нагрузка ERP не соответствует согласованному контракту."""
