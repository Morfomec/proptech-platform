import json
import logging
import secrets
import threading
import time
from typing import Any

import redis
from django.conf import settings

from apps.chat.services.conversation_service import get_conversation_for_user
from apps.chat.services.exceptions import ConversationPermissionError

logger = logging.getLogger(__name__)

WS_TICKET_TTL_SECONDS = 30
WS_TICKET_KEY_PREFIX = "chat:ws_ticket:"


class _InMemoryTicketStore:
    """
    Thread-safe atomic in-memory ticket store used only when REDIS_URL is not
    configured (e.g. local dev without Redis or CI test runners).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, tuple[str, float]] = {}

    def set_ticket(self, key: str, payload: str, ttl_seconds: int) -> None:
        expires_at = time.monotonic() + ttl_seconds
        with self._lock:
            self._items[key] = (payload, expires_at)

    def getdel_ticket(self, key: str) -> str | None:
        now = time.monotonic()
        with self._lock:
            entry = self._items.pop(key, None)
            if entry is None:
                return None
            payload, expires_at = entry
            if now > expires_at:
                return None
            return payload

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


_fallback_store = _InMemoryTicketStore()


def _get_redis_client() -> redis.Redis | None:
    redis_url = getattr(settings, "REDIS_URL", "")
    if not redis_url:
        return None
    return redis.Redis.from_url(redis_url, decode_responses=True)


def issue_ws_ticket(*, user, conversation_id=None) -> dict[str, Any]:
    """
    Issue a cryptographically random, single-use, 30-second WebSocket ticket
    bound to `user` (and optionally `conversation_id`).
    """
    if (
        not user
        or not getattr(user, "is_authenticated", False)
        or not getattr(user, "is_active", False)
    ):
        raise ConversationPermissionError("Authenticated active user required.")

    bound_conversation_id: str | None = None
    if conversation_id is not None:
        conversation = get_conversation_for_user(
            user=user,
            conversation_id=conversation_id,
        )
        bound_conversation_id = str(conversation.id)

    ticket = secrets.token_urlsafe(32)
    key = f"{WS_TICKET_KEY_PREFIX}{ticket}"
    payload = json.dumps(
        {
            "user_id": str(user.id),
            "conversation_id": bound_conversation_id,
        }
    )

    client = _get_redis_client()
    if client is not None:
        try:
            client.set(key, payload, ex=WS_TICKET_TTL_SECONDS)
        finally:
            client.close()
    else:
        _fallback_store.set_ticket(key, payload, WS_TICKET_TTL_SECONDS)

    return {
        "ticket": ticket,
        "expires_in": WS_TICKET_TTL_SECONDS,
    }


def consume_ws_ticket(*, ticket: str | None) -> dict[str, Any] | None:
    """
    Atomically consume and delete a WebSocket ticket (`GETDEL` in Redis).
    Returns the ticket payload dict if valid, or None if missing/expired/reused.
    """
    if not ticket or not isinstance(ticket, str) or len(ticket) > 256:
        return None

    key = f"{WS_TICKET_KEY_PREFIX}{ticket}"
    client = _get_redis_client()
    if client is not None:
        try:
            raw = client.getdel(key)
        except redis.RedisError:
            logger.warning("Failed to consume WebSocket ticket due to Redis error.")
            return None
        finally:
            client.close()
    else:
        raw = _fallback_store.getdel_ticket(key)

    if not raw:
        return None

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None

    if not isinstance(data, dict) or not data.get("user_id"):
        return None
    return data

