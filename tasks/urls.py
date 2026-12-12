from django.urls import path
from . import views

app_name = "tasks"
urlpatterns = [
    path("<uuid:project_id>/create/", views.create, name="create"),
    path("<uuid:project_id>/<uuid:task_id>/edit/", views.edit, name="edit"),
    path("<uuid:project_id>/<uuid:task_id>/move/", views.move, name="move"),
    path("<uuid:project_id>/<uuid:task_id>/delete/", views.delete, name="delete"),
]
