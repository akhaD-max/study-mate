from django.db.models import Q

from .api import PAGE_SIZE
from .models import Notification


def notification_page(*, user, cursor):
    own = Notification.objects.filter(recipient=user, type__in=Notification.Type.values)
    unread_count = own.filter(read_at__isnull=True).count()
    if cursor:
        created_at, identifier = cursor
        own = own.filter(Q(created_at__lt=created_at) | Q(created_at=created_at, pk__lt=identifier))
    page = own.select_related("project").order_by("-created_at", "-id")[:PAGE_SIZE]
    return list(page), unread_count
