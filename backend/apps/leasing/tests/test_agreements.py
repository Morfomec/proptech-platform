from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.documents.models import Document, DocumentType
from apps.documents.services import can_modify_document
from apps.documents.storage import private_document_storage
from apps.leasing.models import Tenancy, TenancyStatus, TenancyTermsHistory, TermsProposalStatus
from apps.leasing.services import (
    accept_tenancy_proposal,
    activate_tenancy,
    create_tenancy,
    reject_tenancy_proposal,
    update_tenancy_proposal,
)
from apps.properties.models import Property, PropertyCategory, PropertyStatus, PropertyType

User = get_user_model()


class IntegratedRentalAgreementTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner_agr@example.com",
            password="StrongPassword123!",
            first_name="Asha",
            last_name="Owner",
            is_active=True,
        )
        self.owner.is_owner = True
        self.owner.save(update_fields=["is_owner"])

        self.tenant = User.objects.create_user(
            email="tenant_agr@example.com",
            password="StrongPassword123!",
            first_name="Ravi",
            last_name="Tenant",
            is_active=True,
        )

        self.other_user = User.objects.create_user(
            email="other_agr@example.com",
            password="StrongPassword123!",
            first_name="Other",
            last_name="User",
            is_active=True,
        )

        self.property = Property.objects.create(
            owner=self.owner,
            title="Palm Grove Apartment",
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.APARTMENT,
            address_line_1="12 MG Road",
            locality="Indiranagar",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            pin_code="560038",
            bedrooms=2,
            bathrooms=Decimal("2.0"),
            status=PropertyStatus.AVAILABLE,
        )

    def tearDown(self):
        for doc in Document.objects.all():
            if doc.file_url and private_document_storage.exists(doc.file_url):
                private_document_storage.delete(doc.file_url)
        super().tearDown()

    def test_agreement_preview_populates_records_exposes_missing_fields_and_blocks_non_owner(self):
        url = reverse("leasing:tenancy-agreement-preview")
        payload = {
            "property_id": str(self.property.id),
            "tenant_id": str(self.tenant.id),
            "start_date": "2026-06-01",
            "end_date": "2027-05-31",
            "monthly_rent": "30000.00",
            "security_deposit": "60000.00",
            "rent_due_day": 5,
            "agreement_details": {
                "notice_period_days": 30,
                "jurisdiction": "Bengaluru, Karnataka",
            },
        }

        self.client.force_authenticate(user=self.tenant)
        forbidden = self.client.post(url, payload, format="json")
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.owner)
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["agreement_snapshot"]["property"]["title"], "Palm Grove Apartment")
        self.assertEqual(data["agreement_snapshot"]["owner"]["email"], "owner_agr@example.com")
        self.assertEqual(data["agreement_snapshot"]["tenant"]["email"], "tenant_agr@example.com")
        self.assertIn("owner_address", data["missing_fields"])
        self.assertIn("tenant_address", data["missing_fields"])
        self.assertNotIn("jurisdiction", data["missing_fields"])
        self.assertIn("Palm Grove Apartment", data["agreement_html"])
        self.assertIn("not constitute a legally binding digital signature", data["agreement_html"])
        self.assertEqual(Tenancy.objects.count(), 0)

    def test_create_accept_generates_immutable_private_pdf_without_kyc_documents(self):
        self.assertEqual(Document.objects.count(), 0)

        tenancy = create_tenancy(
            owner=self.owner,
            property_id=self.property.id,
            tenant=self.tenant,
            start_date=date(2026, 6, 1),
            end_date=date(2027, 5, 31),
            monthly_rent=Decimal("30000.00"),
            security_deposit=Decimal("60000.00"),
            rent_due_day=5,
            agreement_details={
                "owner_address": "100 Residency Rd, Bengaluru",
                "tenant_address": "45 Park St, Bengaluru",
                "notice_period_days": 30,
                "jurisdiction": "Bengaluru, Karnataka",
                "additional_clauses": [{"title": "Pets", "body": "Small pets permitted."}],
            },
        )
        v1 = tenancy.terms_history.get(version=1)
        self.assertEqual(v1.status, TermsProposalStatus.PENDING)
        self.assertIsNotNone(v1.agreement_snapshot)
        self.assertTrue(v1.agreement_html)
        self.assertEqual(len(v1.agreement_hash), 64)
        self.assertIsNone(v1.agreement_document)

        # Tenant accepts via API in a single action
        self.client.force_authenticate(user=self.tenant)
        accept_url = reverse("leasing:tenancy-accept", kwargs={"pk": tenancy.id})
        res = self.client.post(accept_url, REMOTE_ADDR="127.0.0.1")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        v1.refresh_from_db()
        self.assertEqual(v1.status, TermsProposalStatus.ACCEPTED)
        self.assertEqual(v1.accepted_by_id, self.tenant.id)
        self.assertEqual(v1.accepted_ip, "127.0.0.1")
        self.assertIsNotNone(v1.responded_at)
        self.assertIsNotNone(v1.agreement_document)

        doc = v1.agreement_document
        self.assertEqual(doc.document_type, DocumentType.RENTAL_AGREEMENT)
        self.assertEqual(doc.tenancy_id, tenancy.id)
        self.assertEqual(doc.mime_type, "application/pdf")
        self.assertTrue(private_document_storage.exists(doc.file_url))
        with private_document_storage.open(doc.file_url, "rb") as fh:
            self.assertTrue(fh.read(5).startswith(b"%PDF-"))

        # Repeated accept fails without duplicate PDF generation
        dup_res = self.client.post(accept_url)
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Document.objects.filter(tenancy=tenancy).count(), 1)

        # Both owner and tenant can download; unrelated user cannot; neither can mutate the PDF
        download_url = reverse("documents:document-download", kwargs={"pk": doc.id})
        self.assertEqual(self.client.get(download_url).status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.client.get(download_url).status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=self.other_user)
        self.assertIn(
            self.client.get(download_url).status_code,
            [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
        )

        self.assertFalse(can_modify_document(self.tenant, doc))
        self.assertFalse(can_modify_document(self.owner, doc))
        self.client.force_authenticate(user=self.tenant)
        patch_res = self.client.patch(
            reverse("documents:document-detail", kwargs={"pk": doc.id}),
            {"title": "Tampered"},
        )
        self.assertEqual(patch_res.status_code, status.HTTP_403_FORBIDDEN)

        # Activation remains independent and works cleanly
        activated = activate_tenancy(owner=self.owner, tenancy_id=tenancy.id)
        self.assertEqual(activated.status, TenancyStatus.ACTIVE)

    def test_revision_after_acceptance_preserves_original_accepted_version_and_pdf(self):
        tenancy = create_tenancy(
            owner=self.owner,
            property_id=self.property.id,
            tenant=self.tenant,
            start_date=date(2026, 6, 1),
            end_date=date(2027, 5, 31),
            monthly_rent=Decimal("30000.00"),
            security_deposit=Decimal("60000.00"),
            rent_due_day=5,
        )
        accept_tenancy_proposal(tenant=self.tenant, tenancy_id=tenancy.id)
        v1 = tenancy.terms_history.get(version=1)
        v1_hash = v1.agreement_hash
        v1_doc_id = v1.agreement_document_id

        # Owner revises terms -> creates v2 without mutating v1
        update_tenancy_proposal(
            owner=self.owner,
            tenancy_id=tenancy.id,
            monthly_rent=Decimal("32000.00"),
            agreement_details={"notice_period_days": 60},
        )
        v1.refresh_from_db()
        v2 = tenancy.terms_history.get(version=2)

        self.assertEqual(v1.status, TermsProposalStatus.ACCEPTED)
        self.assertEqual(v1.agreement_hash, v1_hash)
        self.assertEqual(v1.agreement_document_id, v1_doc_id)

        self.assertEqual(v2.status, TermsProposalStatus.PENDING)
        self.assertNotEqual(v2.agreement_hash, v1_hash)
        self.assertIsNone(v2.agreement_document)
        self.assertEqual(v2.agreement_snapshot["terms"]["monthly_rent"], "32000.00")

    def test_rejection_and_resubmission_creates_new_version_and_preserves_history(self):
        tenancy = create_tenancy(
            owner=self.owner,
            property_id=self.property.id,
            tenant=self.tenant,
            start_date=date(2026, 6, 1),
            monthly_rent=Decimal("28000.00"),
        )
        reject_tenancy_proposal(
            tenant=self.tenant,
            tenancy_id=tenancy.id,
            reason="Please include 30 days notice period.",
        )
        v1 = tenancy.terms_history.get(version=1)
        self.assertEqual(v1.status, TermsProposalStatus.REJECTED)
        self.assertIsNone(v1.agreement_document)

        update_tenancy_proposal(
            owner=self.owner,
            tenancy_id=tenancy.id,
            agreement_details={"notice_period_days": 30},
        )
        v2 = tenancy.terms_history.get(version=2)
        self.assertEqual(v2.status, TermsProposalStatus.PENDING)
        self.assertEqual(v2.agreement_details["notice_period_days"], 30)

        accept_tenancy_proposal(tenant=self.tenant, tenancy_id=tenancy.id)
        v2.refresh_from_db()
        self.assertEqual(v2.status, TermsProposalStatus.ACCEPTED)
        self.assertIsNotNone(v2.agreement_document)

    def test_accepted_terms_history_save_blocks_field_mutations(self):
        """Even direct model.save() without full_clean() cannot mutate accepted agreement records."""
        from django.core.exceptions import ValidationError

        tenancy = create_tenancy(
            owner=self.owner,
            property_id=self.property.id,
            tenant=self.tenant,
            start_date=date(2026, 6, 1),
            monthly_rent=Decimal("30000.00"),
        )
        accept_tenancy_proposal(tenant=self.tenant, tenancy_id=tenancy.id)
        v1 = tenancy.terms_history.get(version=1)

        v1.monthly_rent = Decimal("1.00")
        with self.assertRaises(ValidationError):
            v1.save()

        v1.refresh_from_db()
        v1.agreement_hash = "0" * 64
        with self.assertRaises(ValidationError):
            v1.save(update_fields=["agreement_hash"])

    def test_outer_transaction_rollback_cleans_up_generated_pdf_file(self):
        """If accept_tenancy_proposal fails after PDF creation, both Document row and file are rolled back."""
        from unittest.mock import patch

        tenancy = create_tenancy(
            owner=self.owner,
            property_id=self.property.id,
            tenant=self.tenant,
            start_date=date(2026, 6, 1),
            monthly_rent=Decimal("30000.00"),
        )

        before_files = (
            set(private_document_storage.listdir("documents")[1])
            if private_document_storage.exists("documents")
            else set()
        )

        with patch(
            "apps.leasing.services.tenancy_service._pause_published_listing",
            side_effect=RuntimeError("Simulated post-PDF failure"),
        ):
            with self.assertRaises(RuntimeError):
                accept_tenancy_proposal(tenant=self.tenant, tenancy_id=tenancy.id)

        self.assertEqual(Document.objects.filter(tenancy=tenancy).count(), 0)
        after_files = (
            set(private_document_storage.listdir("documents")[1])
            if private_document_storage.exists("documents")
            else set()
        )
        self.assertEqual(after_files, before_files)

    def test_preview_blocks_cross_owner_tenancy_id_enumeration(self):
        """An owner cannot pass another owner's tenancy_id with their own property_id."""
        other_owner = User.objects.create_user(
            email="other_owner_agr@example.com",
            password="StrongPassword123!",
            is_active=True,
        )
        other_owner.is_owner = True
        other_owner.save(update_fields=["is_owner"])
        other_prop = Property.objects.create(
            owner=other_owner,
            title="Other Property",
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.APARTMENT,
            address_line_1="99 Other St",
            locality="Koramangala",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            pin_code="560001",
            bedrooms=1,
            bathrooms=Decimal("1.0"),
            status=PropertyStatus.AVAILABLE,
        )
        other_tenancy = create_tenancy(
            owner=other_owner,
            property_id=other_prop.id,
            tenant=self.other_user,
            start_date=date(2026, 6, 1),
            monthly_rent=Decimal("15000.00"),
        )

        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            reverse("leasing:tenancy-agreement-preview"),
            {
                "property_id": str(self.property.id),
                "tenant_id": str(self.tenant.id),
                "tenancy_id": str(other_tenancy.id),
                "start_date": "2026-06-01",
                "monthly_rent": "30000.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_preview_and_proposal_creation_produce_identical_agreement_hash(self):
        """Identical inputs produce the exact same agreement_hash between preview and create_tenancy."""
        payload = {
            "property_id": str(self.property.id),
            "tenant_id": str(self.tenant.id),
            "start_date": "2026-06-01",
            "end_date": "2027-05-31",
            "monthly_rent": "30000.00",
            "security_deposit": "60000.00",
            "rent_due_day": 5,
            "agreement_details": {
                "owner_address": "100 Residency Rd",
                "tenant_address": "45 Park St",
                "notice_period_days": 30,
                "jurisdiction": "Bengaluru, Karnataka",
            },
        }
        self.client.force_authenticate(user=self.owner)
        preview_res = self.client.post(
            reverse("leasing:tenancy-agreement-preview"),
            payload,
            format="json",
        )
        self.assertEqual(preview_res.status_code, status.HTTP_200_OK)
        preview_hash = preview_res.data["data"]["agreement_hash"]

        create_res = self.client.post(
            reverse("leasing:tenancy-list"),
            payload,
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        created_hash = create_res.data["data"]["terms_history"][0]["agreement_hash"]
        self.assertEqual(preview_hash, created_hash)

    def test_revision_omitting_agreement_details_preserves_previous_agreement_details(self):
        """Updating only monthly_rent preserves previously supplied agreement_details in v2."""
        tenancy = create_tenancy(
            owner=self.owner,
            property_id=self.property.id,
            tenant=self.tenant,
            start_date=date(2026, 6, 1),
            monthly_rent=Decimal("30000.00"),
            agreement_details={
                "owner_address": "100 Residency Rd",
                "notice_period_days": 45,
                "jurisdiction": "Bengaluru, Karnataka",
            },
        )

        update_tenancy_proposal(
            owner=self.owner,
            tenancy_id=tenancy.id,
            monthly_rent=Decimal("31500.00"),
        )
        v2 = tenancy.terms_history.get(version=2)
        self.assertEqual(v2.agreement_details["owner_address"], "100 Residency Rd")
        self.assertEqual(v2.agreement_details["notice_period_days"], 45)
        self.assertEqual(v2.agreement_details["jurisdiction"], "Bengaluru, Karnataka")
        self.assertEqual(v2.agreement_snapshot["terms"]["monthly_rent"], "31500.00")

