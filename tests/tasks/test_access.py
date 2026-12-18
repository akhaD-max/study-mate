from django.test import Client
from django.urls import reverse

from applications.models import Application

from .test_views import TaskHTTPTestCase


class TaskAccessTests(TaskHTTPTestCase):
    def test_member_can_see_board_and_change_status_of_assigned_task(self):
        self.client.force_login(self.member)
        response = self.client.get(self.board_url, headers=self.hx)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["create_form"])
        task = response.context["columns"][0][2][0]
        self.assertFalse(hasattr(task, "edit_form"))
        self.assertEqual(task.allowed_transitions, [("IN_PROGRESS", "В работу")])
        self.assertEqual(
            self.client.post(self.status_url, {"status": "IN_PROGRESS"}, headers=self.hx).status_code,
            200,
        )

    def test_member_cannot_create_edit_or_change_another_members_task(self):
        self.client.force_login(self.other_member)
        for url in (self.create_url, self.edit_url, self.status_url):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, headers=self.hx).status_code, 403)

    def test_candidate_outsider_and_former_member_lose_access_to_every_endpoint(self):
        candidate = self.outsider
        for user in (candidate, self.member):
            self.client.force_login(user)
            if user == self.member:
                leave = reverse("applications:leave", args=[self.project.pk])
                self.assertEqual(self.client.post(leave).status_code, 302)
            self.assert_all_endpoints(404)
        Application.objects.create(user=candidate, project=self.project, role=self.role)
        self.client.force_login(candidate)
        self.assert_all_endpoints(404)

    def test_foreign_task_returns_404_for_edit_and_status(self):
        for name in ("edit", "status"):
            url = reverse(f"tasks:{name}", args=[self.other_project.pk, self.task.pk])
            self.assertEqual(self.client.post(url).status_code, 404)

    def test_anonymous_redirects_to_login_from_every_endpoint(self):
        self.client.logout()
        for url, response in self.endpoint_responses():
            self.assertRedirects(
                response, f"{reverse('accounts:login')}?next={url}", fetch_redirect_response=False,
            )

    def test_method_restrictions_and_csrf(self):
        self.assertEqual(self.client.post(self.board_url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for url in (self.create_url, self.edit_url, self.status_url):
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(client.post(url).status_code, 403)

    def endpoint_responses(self):
        return [
            (self.board_url, self.client.get(self.board_url, headers=self.hx)),
            *[(url, self.client.post(url, headers=self.hx))
              for url in (self.create_url, self.edit_url, self.status_url)],
        ]

    def assert_all_endpoints(self, code):
        for url, response in self.endpoint_responses():
            self.assertEqual(response.status_code, code, url)
