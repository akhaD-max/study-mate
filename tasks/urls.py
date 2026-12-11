from django.urls import path

from . import views

app_name = "tasks"

urlpatterns = [
    path("<uuid:project_id>/", views.board, name="board"),
    path("<uuid:project_id>/create/", views.create, name="create"),
    path("<uuid:project_id>/<uuid:task_id>/edit/", views.edit, name="edit"),
    path("<uuid:project_id>/<uuid:task_id>/status/", views.change_status, name="status"),
]
