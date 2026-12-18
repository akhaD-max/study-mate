import uuid
from typing import ClassVar

from django.conf import settings
from django.db import models


class Notification(models.Model):
    """Личное уведомление пользователя о событии в проекте."""

    class Type(models.TextChoices):
        TASK_ASSIGNED = "task_assigned", "Задача назначена"
        APPLICATION_SUBMITTED = "application_submitted", "Поступила заявка"
        APPLICATION_DECIDED = "application_decided", "Заявка рассмотрена"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_notifications",
        verbose_name="получатель",
    )
    type = models.CharField("тип", max_length=32, choices=Type.choices)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name="проект",
    )
    target_id = models.UUIDField("идентификатор цели")
    message = models.CharField("сообщение", max_length=255)
    created_at = models.DateTimeField("создано", auto_now_add=True)
    read_at = models.DateTimeField("прочитано", null=True, blank=True)

    class Meta:
        verbose_name = "уведомление"
        verbose_name_plural = "уведомления"
        ordering: ClassVar[list[str]] = ["-created_at", "-id"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=~models.Q(message=""),
                name="notifications_notification_message_non_empty",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    type__in=[
                        "task_assigned",
                        "application_submitted",
                        # Legacy storage only: excluded from API and admin.
                        "invitation_received",
                        "application_decided",
                    ],
                ),
                name="notifications_notification_type_valid",
            ),
        ]
        indexes: ClassVar[list[models.Index]] = [
            # Личная выдача: получатель, новые сверху, порядок UUID при равном времени.
            models.Index(
                fields=["recipient", "-created_at", "-id"],
                name="notif_recipient_created_idx",
            ),
            # Подсчёт непрочитанных только по строкам с read_at IS NULL.
            models.Index(
                fields=["recipient"],
                condition=models.Q(read_at__isnull=True),
                name="notif_recipient_unread_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_type_display()} для {self.recipient}"
