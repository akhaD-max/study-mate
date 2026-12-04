from django import template

register = template.Library()


@register.filter
def chat_author_name(user):
    return user.full_name or user.email.partition("@")[0]


@register.filter
def chat_side(message, user):
    """Сторона сообщения: свои отображаются справа, чужие — слева."""
    return "ch-message-own" if message.author_id == user.id else "ch-message-other"
