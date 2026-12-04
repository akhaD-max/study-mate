from django.contrib import admin

from .models import Message


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("project", "author", "created_at")
    list_filter = ("created_at",)
    search_fields = ("body",)
    readonly_fields = ("created_at",)
    list_select_related = ("project", "author")
