"""Unit-тесты адаптера ERP: маппинг полей, HTTP-клиент, резолвер описания.

Файл не трогает БД и сеть: HTTP мокается через monkeypatch.
Интеграция страницы с БД — в tests/projects/test_erp_detail_view.py.
"""

import json
import urllib.error
import uuid

import pytest

from projects.erp import adapter, services
from projects.erp.adapter import map_project_payload
from projects.erp.client import ERPClient
from projects.erp.exceptions import (
    ERPMappingError,
    ERPNotConfiguredError,
    ERPResponseError,
    ERPUnavailableError,
)

PROJECT_ID = uuid.UUID("34ddac3b-c44b-46ee-9a9e-fb366557086a")
OTHER_ID = uuid.UUID("a7d9d586-33ee-4269-a4f0-e2f4f3c3e50a")


def erp_payload(**overrides):
    payload = {
        "externalId": str(PROJECT_ID),
        "name": "StudyMate ERP Lab",
        "description": "Учебная команда для платформы StudyMate",
        "status": "OPEN",
        "direction": "Разработка",
        "leaderEmail": "leader@example.com",
    }
    payload.update(overrides)
    return payload


# --- Маппинг полей ERP -> контракт карточки (US-05) ---


def test_map_full_payload():
    info = map_project_payload(erp_payload(), project_id=PROJECT_ID)
    assert info.description == "Учебная команда для платформы StudyMate"
    assert info.title == "StudyMate ERP Lab"
    assert info.status == "open"
    assert info.category_name == "Разработка"
    assert info.author_email == "leader@example.com"
    assert info.external_id == PROJECT_ID
    assert info.source == "erp"


def test_map_description_is_stripped_but_keeps_internal_lines():
    info = map_project_payload(
        erp_payload(description="  Первая строка\nВторая строка  "),
        project_id=PROJECT_ID,
    )
    assert info.description == "Первая строка\nВторая строка"


def test_map_empty_description_is_valid():
    info = map_project_payload(erp_payload(description=""), project_id=PROJECT_ID)
    assert info.description == ""


def test_map_missing_description_raises():
    payload = erp_payload()
    del payload["description"]
    with pytest.raises(ERPMappingError):
        map_project_payload(payload, project_id=PROJECT_ID)


def test_map_null_description_raises():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(description=None), project_id=PROJECT_ID)


def test_map_non_string_description_raises():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(description=5000), project_id=PROJECT_ID)
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(description=["x"]), project_id=PROJECT_ID)


def test_map_too_long_description_raises_not_truncates():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(description="x" * 5001), project_id=PROJECT_ID)
    info = map_project_payload(erp_payload(description="x" * 5000), project_id=PROJECT_ID)
    assert len(info.description) == 5000


def test_map_status_aliases_case_insensitive():
    for raw, expected in [
        ("open", "open"),
        (" RECRUITING ", "open"),
        ("in_progress", "in_progress"),
        ("INWORK", "in_progress"),
        ("done", "completed"),
        ("Completed", "completed"),
        ("CANCELED", "cancelled"),
        ("cancelled", "cancelled"),
    ]:
        assert map_project_payload(erp_payload(status=raw)).status == expected


def test_map_unknown_status_raises():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(status="ARCHIVED"))


def test_map_absent_optional_fields():
    payload = {"description": "Только описание"}
    info = map_project_payload(payload, project_id=PROJECT_ID)
    assert info.description == "Только описание"
    assert info.title is None and info.status is None
    assert info.category_name is None and info.author_email is None
    assert info.external_id is None


def test_map_external_id_must_match_requested_project():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(), project_id=OTHER_ID)


def test_map_external_id_must_be_uuid():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(externalId="not-a-uuid"), project_id=PROJECT_ID)


def test_map_wrong_types_raise():
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(name=123), project_id=PROJECT_ID)
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(direction={"name": "x"}), project_id=PROJECT_ID)
    with pytest.raises(ERPMappingError):
        map_project_payload(erp_payload(leaderEmail=["a@b.c"]), project_id=PROJECT_ID)


def test_map_non_dict_payload_raises():
    with pytest.raises(ERPMappingError):
        map_project_payload(["not", "a", "dict"])


def test_contract_status_values_are_stable():
    # Значения должны совпадать со схемой БД (Project.Status) и контрактом US-05.
    assert adapter.STUDYMATE_STATUSES == {"open", "in_progress", "completed", "cancelled"}
    assert set(adapter.ERP_STATUS_MAP.values()) <= adapter.STUDYMATE_STATUSES


# --- HTTP-клиент (urllib), сеть мокается ---


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self):
        return self._body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def urlopen_stub(payload: bytes, status: int = 200):
    def _open(request, timeout=0):
        assert request.full_url.startswith("http://erp.test")
        assert timeout == 5.0
        return FakeResponse(payload, status)

    return _open


def test_client_fetch_success(monkeypatch):
    seen = {}

    def fake_open(request, timeout=0):
        seen["url"] = request.full_url
        seen["headers"] = dict(request.header_items())
        return FakeResponse(json.dumps(erp_payload()).encode())

    monkeypatch.setattr("projects.erp.client.request.urlopen", fake_open)
    client = ERPClient("http://erp.test/api/", token="secret-token")
    payload = client.fetch_project(PROJECT_ID)
    assert payload["description"] == "Учебная команда для платформы StudyMate"
    assert seen["url"] == f"http://erp.test/api/projects/{PROJECT_ID}"
    assert seen["headers"].get("Authorization") == "Bearer secret-token"
    # Токен передаётся только заголовком, не URL.
    assert "secret-token" not in seen["url"]


def test_client_custom_path_template(monkeypatch):
    monkeypatch.setattr(
        "projects.erp.client.request.urlopen",
        urlopen_stub(json.dumps(erp_payload()).encode()),
    )
    client = ERPClient(
        "http://erp.test",
        path_template="/odata/Projects('guid')/{project_id}",
    )
    assert (
        client._project_url(PROJECT_ID)
        == f"http://erp.test/odata/Projects('guid')/{PROJECT_ID}"
    )


def test_client_http_error_raises_response_error(monkeypatch):
    def fake_open(request, timeout=0):
        raise urllib.error.HTTPError(request.full_url, 500, "boom", {}, None)

    monkeypatch.setattr("projects.erp.client.request.urlopen", fake_open)
    with pytest.raises(ERPResponseError) as error:
        ERPClient("http://erp.test").fetch_project(PROJECT_ID)
    assert "500" in str(error.value)


def test_client_network_errors_raise_unavailable(monkeypatch):
    for exception in (
        urllib.error.URLError("connection refused"),
        TimeoutError("timed out"),
        OSError("network unreachable"),
    ):
        def fake_open(request, timeout=0, _exc=exception):
            raise _exc

        monkeypatch.setattr("projects.erp.client.request.urlopen", fake_open)
        with pytest.raises(ERPUnavailableError):
            ERPClient("http://erp.test").fetch_project(PROJECT_ID)


def test_client_invalid_json_raises_response_error(monkeypatch):
    monkeypatch.setattr(
        "projects.erp.client.request.urlopen",
        urlopen_stub(b"<html>not json</html>"),
    )
    with pytest.raises(ERPResponseError):
        ERPClient("http://erp.test").fetch_project(PROJECT_ID)


def test_client_non_object_json_raises_response_error(monkeypatch):
    monkeypatch.setattr(
        "projects.erp.client.request.urlopen",
        urlopen_stub(b"[1, 2, 3]"),
    )
    with pytest.raises(ERPResponseError):
        ERPClient("http://erp.test").fetch_project(PROJECT_ID)


def test_client_rejects_bad_configuration():
    with pytest.raises(ERPNotConfiguredError):
        ERPClient("")
    with pytest.raises(ERPNotConfiguredError):
        ERPClient("ftp://erp.test")
    with pytest.raises(ERPNotConfiguredError):
        ERPClient("http://erp.test", timeout="abc")
    with pytest.raises(ERPNotConfiguredError):
        ERPClient("http://erp.test", timeout=100)
    with pytest.raises(ERPNotConfiguredError):
        ERPClient("http://erp.test", path_template="/projects/")


def test_client_from_env(monkeypatch):
    monkeypatch.delenv("ERP_API_BASE_URL", raising=False)
    assert ERPClient.is_configured() is False
    with pytest.raises(ERPNotConfiguredError):
        ERPClient.from_env()

    monkeypatch.setenv("ERP_API_BASE_URL", "http://erp.test/api")
    monkeypatch.setenv("ERP_API_TIMEOUT", "7")
    monkeypatch.delenv("ERP_PROJECT_PATH", raising=False)
    assert ERPClient.is_configured() is True
    client = ERPClient.from_env()
    assert client.base_url == "http://erp.test/api"
    assert client.timeout == 7.0
    assert client.path_template == "/projects/{project_id}"

    monkeypatch.setenv("ERP_API_TIMEOUT", "not-a-number")
    with pytest.raises(ERPNotConfiguredError):
        ERPClient.from_env()


# --- Резолвер описания для страницы проекта ---


class FakeProject:
    def __init__(self, description):
        self.pk = PROJECT_ID
        self.description = description


def test_resolve_description_local_when_erp_disabled(monkeypatch):
    monkeypatch.delenv("ERP_API_BASE_URL", raising=False)
    assert services.resolve_project_description(FakeProject("Локальное")) == (
        "Локальное",
        "local",
    )


def test_resolve_description_from_erp(monkeypatch):
    monkeypatch.setenv("ERP_API_BASE_URL", "http://erp.test")

    class FakeClient:
        def fetch_project(self, project_id):
            assert project_id == PROJECT_ID
            return erp_payload(description="Описание из ERP")

    monkeypatch.setattr(
        "projects.erp.services.ERPClient.from_env", classmethod(lambda cls: FakeClient())
    )
    assert services.resolve_project_description(FakeProject("Локальное")) == (
        "Описание из ERP",
        "erp",
    )


def test_resolve_description_falls_back_to_local_on_erp_error(monkeypatch):
    monkeypatch.setenv("ERP_API_BASE_URL", "http://erp.test")

    def broken_from_env(cls):
        raise ERPUnavailableError("нет сети")

    monkeypatch.setattr(
        "projects.erp.services.ERPClient.from_env", classmethod(broken_from_env)
    )
    assert services.resolve_project_description(FakeProject("Локальное")) == (
        "Локальное",
        "local",
    )


def test_resolve_description_empty_erp_description_is_not_replaced(monkeypatch):
    monkeypatch.setenv("ERP_API_BASE_URL", "http://erp.test")

    class FakeClient:
        def fetch_project(self, project_id):
            return erp_payload(description="")

    monkeypatch.setattr(
        "projects.erp.services.ERPClient.from_env", classmethod(lambda cls: FakeClient())
    )
    assert services.resolve_project_description(FakeProject("Локальное")) == ("", "erp")
