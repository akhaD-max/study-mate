from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_aware
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.vary import vary_on_headers

from projects.selectors import get_team_project

from .forms import ChatMessageForm
from .selectors import messages_after, recent_messages
from .services import post_message


def _render_thread(request, template, project, form):
    opened_at = timezone.now()
    messages = recent_messages(project.pk)
    last_message = messages[-1] if messages else None
    return render(request, template, {
        "project": project,
        "chat_messages": messages,
        "form": form,
        "last_created": last_message.created_at.isoformat() if last_message else "",
        "last_id": str(last_message.pk) if last_message else "",
        "poll_after_created": (
            last_message.created_at.isoformat() if last_message else opened_at.isoformat()
        ),
        "poll_after_id": str(last_message.pk) if last_message else str(UUID(int=0)),
    })


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_GET
def thread(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    template = (
        "chat/partials/chat_thread.html"
        if request.headers.get("HX-Request") == "true"
        else "chat/page.html"
    )
    return _render_thread(request, template, project, ChatMessageForm())


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_POST
def send(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    form = ChatMessageForm(request.POST)
    if form.is_valid():
        try:
            post_message(user=request.user, project_id=project.pk, body=form.cleaned_data["body"])
        except PermissionDenied as error:
            raise Http404 from error
        if request.headers.get("HX-Request") != "true":
            return HttpResponseRedirect(reverse("chat:thread", args=[project.pk]))
        form = ChatMessageForm()
    template = (
        "chat/partials/chat_thread.html"
        if request.headers.get("HX-Request") == "true"
        else "chat/page.html"
    )
    return _render_thread(request, template, project, form)


def _parse_cursor(after_created, after_id):
    try:
        created_at = parse_datetime(after_created)
        message_id = UUID(after_id)
    except ValueError:
        return None, None
    if created_at is None or not is_aware(created_at):
        return None, None
    return created_at, message_id


@never_cache
@vary_on_headers("HX-Request")
@login_required
@require_GET
def poll(request, project_id):
    project = get_team_project(project_id=project_id, user=request.user)
    after_created = request.GET.get("after_created", "")
    after_id = request.GET.get("after_id", "")
    created_at, message_id = _parse_cursor(after_created, after_id)
    messages = messages_after(project.pk, created_at, message_id)
    if messages:
        after_created = messages[-1].created_at.isoformat()
        after_id = str(messages[-1].pk)
    return render(request, "chat/partials/chat_poll.html", {
        "project": project,
        "chat_messages": messages,
        "poll_after_created": after_created,
        "poll_after_id": after_id,
    })
