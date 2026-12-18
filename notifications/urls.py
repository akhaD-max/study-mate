from django.urls import path, re_path

from . import views

app_name = "notifications"
urlpatterns = [
    path("notifications", views.index, name="list"),
    path("notifications/<uuid:id>/read", views.read, name="read"),
    re_path(r"^notifications/.*$", views.invalid, name="invalid"),
]
