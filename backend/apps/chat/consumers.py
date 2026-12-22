import json
import uuid

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.db.models import Q

from apps.chat.models import Conversation


def conversation_group_name(conversation_id: uuid.UUID | str) -> str:
    return f"chat_conversation_{conversation_id}"


@database_sync_to_async
def _is_conversation_member(*, user_id, conversation_id: uuid.UUID) -> bool:
    return (
        Conversation.objects.filter(pk=conversation_id)
        .filter(Q(owner_id=user_id) | Q(participant_id=user_id))
        .exists()
    )


class ChatConsumer(AsyncWebsocketConsumer):
    """
    Authenticated WebSocket consumer for real-time delivery of persisted chat
    messages. Clients cannot send or spoof messages over WebSockets; message
    persistence and broadcasting are driven exclusively by the REST service.
    """

    group_name: str | None = None

    async def connect(self):
        user = self.scope.get("user")
        if (
            not user
            or not getattr(user, "is_authenticated", False)
            or not getattr(user, "is_active", False)
        ):
            await self.close(code=4401)
            return

        raw_conversation_id = (
            self.scope.get("url_route", {})
            .get("kwargs", {})
            .get("conversation_id")
        )
        try:
            conversation_uuid = uuid.UUID(str(raw_conversation_id))
        except (ValueError, TypeError):
            await self.close(code=4404)
            return

        bound_conversation_id = self.scope.get("ws_ticket_conversation_id")
        if bound_conversation_id and str(bound_conversation_id) != str(conversation_uuid):
            await self.close(code=4403)
            return

        is_member = await _is_conversation_member(
            user_id=user.id,
            conversation_id=conversation_uuid,
        )
        if not is_member:
            await self.close(code=4403)
            return

        self.group_name = conversation_group_name(conversation_uuid)
        if self.channel_layer is not None:
            await self.channel_layer.group_add(self.group_name, self.channel_name)

        await self.accept()

    async def disconnect(self, close_code):
        if self.group_name and self.channel_layer is not None:
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "chat.error",
                    "error": "Direct WebSocket message sending is not supported.",
                }
            )
        )
        await self.close(code=4400)

    async def chat_message(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "chat.message",
                    "data": event["payload"],
                }
            )
        )

    async def chat_read(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "chat.read",
                    "data": event["payload"],
                }
            )
        )

    async def chat_message_updated(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "chat.message_updated",
                    "data": event["payload"],
                }
            )
        )

    async def chat_message_deleted(self, event):
        await self.send(
            text_data=json.dumps(
                {
                    "type": "chat.message_deleted",
                    "data": event["payload"],
                }
            )
        )


ChatAuthConsumer = ChatConsumer
