from django.db.models import Q

from .models import Message


def recent_messages(project_id, limit=50):
    messages = list(
        Message.objects.filter(project_id=project_id)
        .select_related("author").order_by("-created_at", "-id")[:limit]
    )
    messages.reverse()
    return messages


def messages_after(project_id, after_created, after_id, limit=100):
    if not after_created or not after_id:
        return []
    return list(
        Message.objects.filter(project_id=project_id)
        .filter(Q(created_at__gt=after_created) | Q(created_at=after_created, id__gt=after_id))
        .select_related("author").order_by("created_at", "id")[:limit]
    )
