from django import forms

from .models import Message
from .services import BODY_MAX_LENGTH, BODY_MAX_LENGTH_ERROR, BODY_REQUIRED_ERROR


class ChatMessageForm(forms.ModelForm):
    body = forms.CharField(
        label="Сообщение",
        max_length=BODY_MAX_LENGTH,
        strip=True,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Сообщение команде…"}),
        error_messages={
            "required": BODY_REQUIRED_ERROR,
            "max_length": BODY_MAX_LENGTH_ERROR,
        },
    )

    class Meta:
        model = Message
        fields = ("body",)
