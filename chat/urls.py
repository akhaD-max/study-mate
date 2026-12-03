from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("<uuid:project_id>/", views.thread, name="thread"),
    path("<uuid:project_id>/send/", views.send, name="send"),
    path("<uuid:project_id>/poll/", views.poll, name="poll"),
]
