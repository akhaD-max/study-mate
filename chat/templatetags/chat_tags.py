from django import template

register = template.Library()


@register.filter
def chat_author_name(user):
    return user.full_name or user.email.partition("@")[0]
