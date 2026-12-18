import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import Client, TestCase

from notifications.api import parse_cursor, read_response, timestamp


class ApiGuardTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.url = f"/notifications/{uuid4()}/read"

    def test_priority_and_privacy(self):
        for response, status, code in (
            (self.client.get("/notifications", HTTP_HX_REQUEST="true"), 401, "authentication_required"),
            (self.client.patch(self.url), 401, "authentication_required"),
            (self.client.patch(self.url + "/"), 404, "not_found"),
            (self.client.get("/notifications/"), 404, "not_found"),
            (self.client.patch("/notifications/abc/read"), 404, "not_found"),
        ):
            self.assertEqual(response.status_code, status)
            self.assertEqual(response.json()["error"]["code"], code)
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertIn("Cookie", response["Vary"])
            self.assertNotIn("HX-Redirect", response)
        for response, method in (
            (self.client.patch("/notifications"), "GET"), (self.client.get(self.url), "PATCH"),
        ):
            self.assertEqual(response.status_code, 405)
            self.assertEqual(response["Allow"], method)

    def test_csrf_for_authenticated_user(self):
        self.client.get("/accounts/login/")
        self.client.force_login(get_user_model().objects.create_user(email="api@example.org"))
        failed = self.client.patch(self.url)
        self.assertEqual(failed.status_code, 403)
        self.assertEqual(failed.json()["error"]["code"], "csrf_failed")
        token = self.client.cookies["csrftoken"].value
        self.assertEqual(self.client.patch(self.url, HTTP_X_CSRFTOKEN=token).status_code, 404)
        self.assertEqual(self.client.get("/notifications?recipient=other").status_code, 400)
        for url, body in ((self.url + "?recipient=other", b""), (self.url, b"{}")):
            response = self.client.patch(url, data=body, HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["error"]["code"], "invalid_request")
        html = self.client.post("/accounts/logout/")
        self.assertEqual(html.status_code, 403)
        self.assertTrue(html["Content-Type"].startswith("text/html"))


def test_cursor_and_read_precision():
    identifier = uuid4()
    date = datetime(2026, 12, 18, 7, 31, 8, 12345, tzinfo=UTC)
    raw = "2026-12-18T07:31:08.012345Z"
    assert timestamp(date) == raw
    assert parse_cursor(QueryDict("")) is None
    params = QueryDict(f"beforeCreatedAt={raw}&beforeId={identifier}")
    assert parse_cursor(params) == (date, identifier)
    response = read_response(notification_id=identifier, read_at=date)
    assert json.loads(response.content) == {"id": str(identifier), "readAt": raw}


def test_invalid_parameters():
    pair = "beforeCreatedAt=2026-12-18T07:31:08.012345Z&beforeId=aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    for query in (
        "recipient=other", "beforeId=bad", pair + "&beforeId=bad", pair + "&recipient=other",
        pair.replace("012345", "012"), pair.replace("aaaa", "AAAA"), pair.replace("Z", ""),
    ):
        with pytest.raises(ValueError):
            parse_cursor(QueryDict(query))
