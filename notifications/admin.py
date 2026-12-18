from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("type", "recipient", "project", "created_at", "read_at")
    list_filter = ("type",)
    search_fields = ("recipient__email", "project__title")
    readonly_fields = ("target_id", "created_at", "read_at")
    list_select_related = ("recipient", "project")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(type__in=Notification.Type.values)
