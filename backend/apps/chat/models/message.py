from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models.base import BaseModel


class Message(BaseModel):
    """
    Represents a single chat message within a Conversation.
    Chronologically ordered (oldest first). Conversation summary fields
    (last_message_at, last_message_preview) are updated atomically by the
    message service layer, not inside Message.save().
    """

    MAX_BODY_LENGTH = 4000

    conversation = models.ForeignKey(
        "chat.Conversation",
        on_delete=models.CASCADE,
        related_name="messages",
        db_column="conversation_id",
    )

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_chat_messages",
        db_column="sender_id",
    )

    body = models.CharField(max_length=MAX_BODY_LENGTH, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "chat_messages"
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(body="") | Q(deleted_at__isnull=False),
                name="chk_chat_msg_body_not_empty",
            ),
        ]
        indexes = [
            models.Index(
                fields=["conversation", "created_at", "id"],
                name="idx_chat_msg_conv_created",
            ),
            models.Index(
                fields=["sender", "created_at"],
                name="idx_chat_msg_sender_created",
            ),
        ]

    def clean(self):
        super().clean()

        if self.deleted_at is None:
            if self.body is None or not str(self.body).strip():
                raise ValidationError({"body": "Message body cannot be empty."})

            if len(self.body) > self.MAX_BODY_LENGTH:
                raise ValidationError(
                    {"body": f"Message body cannot exceed {self.MAX_BODY_LENGTH} characters."}
                )

        if self.conversation_id and self.sender_id:
            try:
                conversation = self.conversation
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"conversation": "Conversation does not exist."}
                )

            if conversation._state.adding:
                raise ValidationError(
                    {"conversation": "Conversation must be saved before adding messages."}
                )

            if self.sender_id not in (
                conversation.owner_id,
                conversation.participant_id,
            ):
                raise ValidationError(
                    {"sender": "Sender must be either the conversation owner or participant."}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Message({self.id} in {self.conversation_id} by {self.sender_id})"

