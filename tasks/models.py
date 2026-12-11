import uuid
from typing import ClassVar

from django.conf import settings
from django.db import models


class Task(models.Model):
    class Status(models.TextChoices):
        TODO = "TODO", "К выполнению"
        IN_PROGRESS = "IN_PROGRESS", "В работе"
        DONE = "DONE", "Готово"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="tasks",
        verbose_name="проект",
    )
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_tasks",
        verbose_name="автор",
    )
    assignee = models.ForeignKey(
        "projects.ProjectMember",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tasks",
        verbose_name="исполнитель",
    )
    title = models.CharField("название", max_length=200)
    description = models.TextField(
        "описание",
        max_length=5000,
        blank=True,
        default="",
    )
    status = models.CharField(
        "статус",
        max_length=20,
        choices=Status.choices,
        default=Status.TODO,
    )
    due_date = models.DateField("срок", null=True, blank=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)

    class Meta:
        verbose_name = "задача"
        verbose_name_plural = "задачи"
        ordering: ClassVar[tuple[str, ...]] = ("-created_at", "id")
        indexes: ClassVar[list[models.Index]] = [
            models.Index(
                fields=["project", "status"],
                name="tasks_task_project_status_idx",
            ),
        ]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=~models.Q(title=""),
                name="tasks_task_title_non_empty",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["TODO", "IN_PROGRESS", "DONE"]),
                name="tasks_task_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.title
