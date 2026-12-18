from django.db import transaction
from django.utils import timezone

from .events import application_event, task_assigned
from .models import Notification


def notify_assignment(task, *, previous_user_id):
    fields = task_assigned(task, previous_user_id=previous_user_id)
    if fields:
        Notification.objects.create(**fields)


def notify_application(application, *, previous_status):
    fields = application_event(application, previous_status=previous_status)
    if fields:
        Notification.objects.create(**fields)


@transaction.atomic
def mark_read(*, user, notification_id):
    own = Notification.objects.filter(pk=notification_id, recipient=user, type__in=Notification.Type.values)
    own.filter(read_at__isnull=True).update(read_at=timezone.now())
    return own.values_list("read_at", flat=True).first()
