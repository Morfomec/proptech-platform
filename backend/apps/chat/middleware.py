from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

from apps.chat.services.ws_ticket_service import consume_ws_ticket

User = get_user_model()


@database_sync_to_async
def _resolve_user_from_ticket(ticket: str | None):
    payload = consume_ws_ticket(ticket=ticket)
    if payload is None:
        return AnonymousUser(), None

    user = User.objects.filter(pk=payload["user_id"], is_active=True).first()
    if user is None:
        return AnonymousUser(), None

    return user, payload.get("conversation_id")


class TicketAuthMiddleware(BaseMiddleware):
    """
    Channels ASGI middleware authenticating WebSocket connections via a
    single-use opaque Redis ticket (`?ticket=<opaque-ticket>`).
    JWT tokens in query parameters are never accepted.
    """

    async def __call__(self, scope, receive, send):
        query_string = scope.get("query_string", b"").decode("utf-8", errors="ignore")
        params = parse_qs(query_string, keep_blank_values=False)

        # Explicitly reject query-param JWTs; only opaque `ticket` is supported.
        ticket_values = params.get("ticket")
        ticket = ticket_values[0] if ticket_values and len(ticket_values) == 1 else None

        user, bound_conversation_id = await _resolve_user_from_ticket(ticket)
        scope["user"] = user
        scope["ws_ticket_conversation_id"] = bound_conversation_id
        return await super().__call__(scope, receive, send)

