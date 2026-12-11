from django import forms

from projects.models import ProjectMember

from .models import Task


class AssigneeChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, membership):
        user = membership.user
        name = user.full_name or user.email.partition("@")[0]
        return f"{name} · {membership.role.name}"


class TaskForm(forms.ModelForm):
    title = forms.CharField(
        label="Название",
        min_length=3,
        max_length=200,
        strip=True,
        error_messages={
            "required": "Название задачи не может быть пустым.",
            "min_length": "Название короче 3 символов.",
            "max_length": "Название длиннее 200 символов.",
        },
    )
    description = forms.CharField(
        label="Описание", max_length=5000, required=False, widget=forms.Textarea(attrs={"rows": 4}),
    )
    due_date = forms.DateField(
        label="Срок",
        required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    assignee = AssigneeChoiceField(
        label="Исполнитель",
        empty_label="Не назначен",
        required=False,
        queryset=ProjectMember.objects.none(),
        error_messages={"invalid_choice": "Исполнитель должен быть участником этого проекта."},
    )

    class Meta:
        model = Task
        fields = ("title", "description", "assignee", "due_date")

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = (
            ProjectMember.objects.filter(project=project)
            .select_related("user", "role")
            .order_by("user__full_name")
        )
