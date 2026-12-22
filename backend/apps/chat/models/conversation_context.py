from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models.base import BaseModel


class ConversationContext(BaseModel):
    """
    Links a Conversation to a specific Listing, Application, or Tenancy context.
    Preserves historical context records across listing, application, and tenancy
    lifecycle transitions.
    """

    conversation = models.ForeignKey(
        "chat.Conversation",
        on_delete=models.CASCADE,
        related_name="contexts",
        db_column="conversation_id",
    )

    listing = models.ForeignKey(
        "listings.Listing",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="chat_contexts",
        db_column="listing_id",
    )

    application = models.ForeignKey(
        "leasing.Application",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="chat_contexts",
        db_column="application_id",
    )

    tenancy = models.ForeignKey(
        "leasing.Tenancy",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="chat_contexts",
        db_column="tenancy_id",
    )

    title_snapshot = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "chat_conversation_contexts"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (
                        Q(listing__isnull=False)
                        & Q(application__isnull=True)
                        & Q(tenancy__isnull=True)
                    )
                    | (
                        Q(listing__isnull=True)
                        & Q(application__isnull=False)
                        & Q(tenancy__isnull=True)
                    )
                    | (
                        Q(listing__isnull=True)
                        & Q(application__isnull=True)
                        & Q(tenancy__isnull=False)
                    )
                ),
                name="chk_chat_ctx_exactly_one_target",
            ),
            models.UniqueConstraint(
                fields=["conversation", "listing"],
                condition=Q(listing__isnull=False),
                name="uq_chat_ctx_conv_listing",
            ),
            models.UniqueConstraint(
                fields=["conversation", "application"],
                condition=Q(application__isnull=False),
                name="uq_chat_ctx_conv_application",
            ),
            models.UniqueConstraint(
                fields=["conversation", "tenancy"],
                condition=Q(tenancy__isnull=False),
                name="uq_chat_ctx_conv_tenancy",
            ),
        ]
        indexes = [
            models.Index(
                fields=["conversation", "is_active", "-created_at"],
                name="idx_chat_ctx_conv_active",
            ),
        ]

    def clean(self):
        super().clean()

        targets = [
            bool(self.listing_id),
            bool(self.application_id),
            bool(self.tenancy_id),
        ]
        target_count = sum(targets)
        if target_count == 0:
            raise ValidationError(
                "Context must reference exactly one of listing, application, or tenancy."
            )
        if target_count > 1:
            raise ValidationError(
                "Context cannot reference more than one of listing, application, or tenancy."
            )

        if not self.conversation_id:
            return

        conv = self.conversation
        if conv.property.owner_id != conv.owner_id:
            raise ValidationError(
                {"conversation": "Conversation owner must own the conversation property."}
            )

        if self.listing_id:
            listing = self.listing
            if listing.property_id != conv.property_id:
                raise ValidationError(
                    {"listing": "Listing must belong to the same property as the conversation."}
                )
            if listing.property.owner_id != conv.owner_id:
                raise ValidationError(
                    {"listing": "Listing owner must match the conversation owner."}
                )

        elif self.application_id:
            application = self.application
            app_property = application.listing.property
            if app_property.id != conv.property_id:
                raise ValidationError(
                    {
                        "application": (
                            "Application must belong to the same property as the conversation."
                        )
                    }
                )
            if app_property.owner_id != conv.owner_id:
                raise ValidationError(
                    {"application": "Application owner must match the conversation owner."}
                )
            if application.applicant_id != conv.participant_id:
                raise ValidationError(
                    {
                        "application": (
                            "Application applicant must match the conversation participant."
                        )
                    }
                )

        elif self.tenancy_id:
            tenancy = self.tenancy
            if tenancy.property_id != conv.property_id:
                raise ValidationError(
                    {"tenancy": "Tenancy must belong to the same property as the conversation."}
                )
            if tenancy.property.owner_id != conv.owner_id:
                raise ValidationError(
                    {"tenancy": "Tenancy owner must match the conversation owner."}
                )
            if tenancy.tenant_id != conv.participant_id:
                raise ValidationError(
                    {"tenancy": "Tenancy tenant must match the conversation participant."}
                )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        if self.listing_id:
            target = f"listing={self.listing_id}"
        elif self.application_id:
            target = f"application={self.application_id}"
        else:
            target = f"tenancy={self.tenancy_id}"
        return f"ConversationContext({self.conversation_id}, {target})"

