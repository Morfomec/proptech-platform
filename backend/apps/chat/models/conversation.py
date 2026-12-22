from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from apps.core.models.base import BaseModel


class Conversation(BaseModel):
    """
    Represents a conversation thread between a property owner and an interested user
    for a specific property.
    """

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owner_conversations",
        db_column="owner_id",
    )

    participant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="participant_conversations",
        db_column="participant_id",
    )

    property = models.ForeignKey(
        "properties.Property",
        on_delete=models.PROTECT,
        related_name="conversations",
        db_column="property_id",
    )

    last_message_at = models.DateTimeField(null=True, blank=True)
    last_message_preview = models.CharField(max_length=255, blank=True, default="")

    owner_last_read_at = models.DateTimeField(null=True, blank=True)
    participant_last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "chat_conversations"
        ordering = ["-last_message_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "participant", "property"],
                name="uq_chat_conv_owner_participant_prop",
            ),
            models.CheckConstraint(
                condition=~Q(owner=F("participant")),
                name="chk_chat_conv_owner_not_participant",
            ),
        ]
        indexes = [
            models.Index(
                fields=["owner", "-last_message_at", "-created_at"],
                name="idx_chat_conv_owner_recent",
            ),
            models.Index(
                fields=["participant", "-last_message_at", "-created_at"],
                name="idx_chat_conv_part_recent",
            ),
            models.Index(
                fields=["property", "-created_at"],
                name="idx_chat_conv_property",
            ),
        ]

    def clean(self):
        super().clean()
        if self.owner_id and self.participant_id and self.owner_id == self.participant_id:
            raise ValidationError(
                {"participant": "Owner and participant cannot be the same user."}
            )
        if self.property_id and self.owner_id:
            if self.property.owner_id != self.owner_id:
                raise ValidationError(
                    {"owner": "Conversation owner must be the owner of the associated property."}
                )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"Conversation({self.owner_id} <-> {self.participant_id} @ {self.property_id})"

