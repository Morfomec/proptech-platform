import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.leasing.models.tenancy import Tenancy


class TermsProposalStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    SUPERSEDED = "superseded", "Superseded"


class TenancyTermsHistory(models.Model):
    """
    Append-only record of proposed tenancy agreement terms.
    Preserves historical versions and tenant decisions when owners create or revise proposals.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    tenancy = models.ForeignKey(
        Tenancy,
        on_delete=models.PROTECT,
        related_name="terms_history",
        db_column="tenancy_id",
    )

    version = models.PositiveIntegerField(
        help_text="Sequential version number of the proposal for this tenancy.",
    )

    status = models.CharField(
        max_length=20,
        choices=TermsProposalStatus.choices,
        default=TermsProposalStatus.PENDING,
        help_text="Current decision status of this proposal terms version.",
    )

    responded_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the tenant accepted, rejected, or proposal was superseded.",
    )

    rejection_reason = models.TextField(
        null=True,
        blank=True,
        help_text="Tenant rejection reason for this specific proposal terms version.",
    )

    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tenancy_terms_proposals",
        db_column="proposed_by_id",
    )

    monthly_rent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    security_deposit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    start_date = models.DateField()

    end_date = models.DateField(
        null=True,
        blank=True,
    )

    rent_due_day = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
    )

    notes = models.TextField(
        null=True,
        blank=True,
    )

    agreement_details = models.JSONField(
        default=dict,
        blank=True,
        help_text="Owner-supplied agreement-specific terms and metadata.",
    )

    agreement_snapshot = models.JSONField(
        null=True,
        blank=True,
        help_text="Immutable server-generated snapshot of property, owner, tenant, and tenancy terms.",
    )

    agreement_html = models.TextField(
        blank=True,
        default="",
        help_text="Server-rendered HTML preview of the rental agreement for this version.",
    )

    agreement_hash = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="SHA-256 digest of the canonical agreement snapshot and rendered HTML.",
    )

    agreement_document = models.OneToOneField(
        "documents.Document",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="terms_agreement",
        db_column="agreement_document_id",
        help_text="Final immutable PDF document generated upon tenant acceptance.",
    )

    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="accepted_tenancy_terms",
        db_column="accepted_by_id",
        help_text="User who accepted this proposal and agreement version.",
    )

    accepted_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
        help_text="Client IP address recorded at electronic acceptance.",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tenancy_terms_history"
        ordering = ["version"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenancy", "version"],
                name="uq_tenancy_terms_history_tenancy_version",
            ),
        ]

    IMMUTABLE_HISTORICAL_FIELDS = (
        "tenancy_id",
        "version",
        "status",
        "responded_at",
        "rejection_reason",
        "proposed_by_id",
        "monthly_rent",
        "security_deposit",
        "start_date",
        "end_date",
        "rent_due_day",
        "notes",
        "agreement_details",
        "agreement_snapshot",
        "agreement_html",
        "agreement_hash",
        "agreement_document_id",
        "accepted_by_id",
        "accepted_ip",
    )

    def _validate_immutability(self):
        if not self.pk:
            return
        current = TenancyTermsHistory.objects.filter(pk=self.pk).first()
        if not current or current.status == TermsProposalStatus.PENDING:
            return

        changed_fields = [
            field_name
            for field_name in self.IMMUTABLE_HISTORICAL_FIELDS
            if getattr(current, field_name) != getattr(self, field_name)
        ]
        if changed_fields:
            raise ValidationError(
                {
                    "status": (
                        f"Historical terms record cannot be modified once in '{current.status}' "
                        f"status (attempted changes: {', '.join(changed_fields)})."
                    )
                }
            )

    def clean(self):
        super().clean()
        self._validate_immutability()

    def save(self, *args, **kwargs):
        self._validate_immutability()
        return super().save(*args, **kwargs)

    def transition_status(
        self,
        new_status,
        *,
        responded_at=None,
        rejection_reason=None,
        accepted_by=None,
        accepted_ip=None,
        agreement_document=None,
    ):
        if self.status != TermsProposalStatus.PENDING:
            raise ValidationError(
                {"status": f"Terms history v{self.version} cannot transition from '{self.status}'."}
            )
        self.status = new_status
        self.responded_at = responded_at
        update_fields = ["status", "responded_at"]

        if rejection_reason is not None:
            self.rejection_reason = rejection_reason
            update_fields.append("rejection_reason")
        if accepted_by is not None:
            self.accepted_by = accepted_by
            update_fields.append("accepted_by")
        if accepted_ip is not None:
            self.accepted_ip = accepted_ip
            update_fields.append("accepted_ip")
        if agreement_document is not None:
            self.agreement_document = agreement_document
            update_fields.append("agreement_document")

        self.full_clean()
        self.save(update_fields=update_fields)

    def __str__(self):
        return f"Tenancy {self.tenancy_id} Terms v{self.version} ({self.status})"

