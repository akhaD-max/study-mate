from django import forms

from projects.models import ProjectMember
from .models import Task


class MemberChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.user.get_full_name() or obj.user.email


class TaskForm(forms.ModelForm):
    assignee = MemberChoiceField(label="Исполнитель", queryset=ProjectMember.objects.none(), required=False, empty_label="Не назначен")

    class Meta:
        model = Task
        fields = ("title", "description", "assignee", "due_date")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "due_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = project.memberships.select_related("user").order_by("user__full_name", "pk")
