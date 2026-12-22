import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework.throttling import ScopedRateThrottle

from apps.chat.models import Conversation, Message
from apps.chat.services import get_or_create_conversation, send_message
from apps.leasing.models import (
    Application,
    ApplicationStatus,
    Tenancy,
    TenancyStatus,
)
from apps.listings.models import Listing, ListingStatus, ReviewStatus
from apps.properties.models import (
    Property,
    PropertyCategory,
    PropertyImage,
    PropertyStatus,
    PropertyType,
)

User = get_user_model()


class ChatConversationAPITests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="chat_owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="One",
            is_active=True,
            is_owner=True,
        )
        self.other_owner = User.objects.create_user(
            email="chat_other_owner@example.com",
            password="securepassword123",
            first_name="Other",
            last_name="Owner",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="chat_tenant@example.com",
            password="securepassword123",
            first_name="Tenant",
            last_name="One",
            is_active=True,
        )
        self.other_user = User.objects.create_user(
            email="chat_stranger@example.com",
            password="securepassword123",
            first_name="Stranger",
            last_name="User",
            is_active=True,
        )
        self.inactive_user = User.objects.create_user(
            email="chat_inactive@example.com",
            password="securepassword123",
            first_name="Inactive",
            last_name="User",
            is_active=False,
        )

        self.prop_public_1 = self._create_property(
            self.owner, title="Green Valley 101", with_image=True
        )
        self.listing_public_1 = self._create_listing(
            self.prop_public_1,
            title="Green Valley Offer",
            listing_status=ListingStatus.PUBLISHED,
            review_status=ReviewStatus.APPROVED,
        )

        self.prop_public_2 = self._create_property(
            self.owner, title="Skyline Studio 202", with_image=True
        )
        self.listing_public_2 = self._create_listing(
            self.prop_public_2,
            title="Skyline Offer",
            listing_status=ListingStatus.PUBLISHED,
            review_status=ReviewStatus.APPROVED,
        )

        self.prop_draft = self._create_property(
            self.owner,
            title="Draft Loft",
            prop_status=PropertyStatus.DRAFT,
            with_image=True,
        )
        self.listing_draft = self._create_listing(
            self.prop_draft,
            title="Draft Offer",
            listing_status=ListingStatus.DRAFT,
            review_status=ReviewStatus.DRAFT,
        )

        self.other_owner_prop = self._create_property(
            self.other_owner, title="Other Owner Villa", with_image=True
        )
        self.other_owner_listing = self._create_listing(
            self.other_owner_prop,
            title="Other Offer",
            listing_status=ListingStatus.PUBLISHED,
            review_status=ReviewStatus.APPROVED,
        )

        self.list_url = reverse("chat:conversation-list")

    def _create_property(
        self,
        owner,
        *,
        title,
        prop_status=PropertyStatus.AVAILABLE,
        with_image=False,
    ):
        prop = Property.objects.create(
            owner=owner,
            title=title,
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.APARTMENT,
            address_line_1="10 Main Road",
            locality="Indiranagar",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            pin_code="560038",
            bedrooms=2,
            bathrooms=Decimal("2.0"),
            status=prop_status,
        )
        if with_image:
            PropertyImage.objects.create(
                property=prop,
                image_url="https://example.com/photo.png",
                is_primary=True,
            )
        return prop

    def _create_listing(
        self,
        prop,
        *,
        title,
        listing_status=ListingStatus.PUBLISHED,
        review_status=ReviewStatus.APPROVED,
    ):
        return Listing.objects.create(
            property=prop,
            title=title,
            monthly_rent=Decimal("20000.00"),
            security_deposit=Decimal("40000.00"),
            status=listing_status,
            review_status=review_status,
        )

    def test_unauthenticated_requests_rejected(self):
        res_post = self.client.post(
            self.list_url, {"property_id": str(self.prop_public_1.id)}, format="json"
        )
        res_get = self.client.get(self.list_url)
        self.assertEqual(res_post.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res_get.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_participant_initiates_reuses_and_separates_by_property(self):
        self.client.force_authenticate(user=self.participant)

        # Even if client passes an arbitrary owner_id, server resolves Property.owner
        res1 = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_1.id),
                "owner_id": str(self.other_owner.id),
            },
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        data1 = res1.data["data"]
        self.assertEqual(data1["role"], "participant")
        self.assertEqual(data1["counterpart"]["id"], str(self.owner.id))
        self.assertEqual(data1["counterpart"]["full_name"], "Owner One")
        self.assertNotIn("email", data1["counterpart"])
        self.assertNotIn("phone_number", data1["counterpart"])
        self.assertEqual(data1["property"]["id"], str(self.prop_public_1.id))
        self.assertIsNotNone(data1["property"]["primary_image_url"])

        # Repeated initiation reuses existing conversation (200 OK)
        res_repeat = self.client.post(
            self.list_url, {"property_id": str(self.prop_public_1.id)}, format="json"
        )
        self.assertEqual(res_repeat.status_code, status.HTTP_200_OK)
        self.assertEqual(res_repeat.data["data"]["id"], data1["id"])
        self.assertEqual(Conversation.objects.count(), 1)

        # Different property creates a separate conversation
        res2 = self.client.post(
            self.list_url, {"property_id": str(self.prop_public_2.id)}, format="json"
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(res2.data["data"]["id"], data1["id"])
        self.assertEqual(Conversation.objects.count(), 2)

    def test_non_owner_cannot_initiate_for_non_public_property_but_existing_reusable_after_close(self):
        self.client.force_authenticate(user=self.participant)

        # Draft/unlisted property rejected for new inquiry
        res_draft = self.client.post(
            self.list_url, {"property_id": str(self.prop_draft.id)}, format="json"
        )
        self.assertEqual(res_draft.status_code, status.HTTP_400_BAD_REQUEST)

        # Initiate while published -> 201
        res_ok = self.client.post(
            self.list_url, {"property_id": str(self.prop_public_1.id)}, format="json"
        )
        self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED)

        # Close listing -> existing conversation still reusable (200)
        self.listing_public_1.status = ListingStatus.CLOSED
        self.listing_public_1.save(update_fields=["status", "updated_at"])

        res_reused = self.client.post(
            self.list_url, {"property_id": str(self.prop_public_1.id)}, format="json"
        )
        self.assertEqual(res_reused.status_code, status.HTTP_200_OK)
        self.assertEqual(res_reused.data["data"]["id"], res_ok.data["data"]["id"])

    def test_self_contact_rejected(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_1.id),
                "participant_id": str(self.owner.id),
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_initiation_requires_application_or_tenancy_for_that_property(self):
        self.client.force_authenticate(user=self.owner)

        # Arbitrary user without Application or Tenancy -> 403
        res_arbitrary = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_1.id),
                "participant_id": str(self.other_user.id),
            },
            format="json",
        )
        self.assertEqual(res_arbitrary.status_code, status.HTTP_403_FORBIDDEN)

        # Inactive user -> 404
        res_inactive = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_1.id),
                "participant_id": str(self.inactive_user.id),
            },
            format="json",
        )
        self.assertEqual(res_inactive.status_code, status.HTTP_404_NOT_FOUND)

        # Application on prop_public_2 does NOT authorize owner initiation on prop_public_1
        Application.objects.create(
            listing=self.listing_public_2,
            applicant=self.participant,
            status=ApplicationStatus.SUBMITTED,
        )
        res_wrong_prop = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_1.id),
                "participant_id": str(self.participant.id),
            },
            format="json",
        )
        self.assertEqual(res_wrong_prop.status_code, status.HTTP_403_FORBIDDEN)

        # Application on prop_public_2 DOES authorize owner initiation on prop_public_2
        res_app_ok = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_2.id),
                "participant_id": str(self.participant.id),
            },
            format="json",
        )
        self.assertEqual(res_app_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_app_ok.data["data"]["role"], "owner")
        self.assertEqual(res_app_ok.data["data"]["counterpart"]["id"], str(self.participant.id))
        self.assertNotIn("email", res_app_ok.data["data"]["counterpart"])

        # Tenancy on prop_public_1 DOES authorize owner initiation on prop_public_1
        Tenancy.objects.create(
            property=self.prop_public_1,
            tenant=self.other_user,
            start_date=date(2027, 1, 1),
            monthly_rent=Decimal("20000.00"),
            status=TenancyStatus.PENDING,
        )
        res_tenancy_ok = self.client.post(
            self.list_url,
            {
                "property_id": str(self.prop_public_1.id),
                "participant_id": str(self.other_user.id),
            },
            format="json",
        )
        self.assertEqual(res_tenancy_ok.status_code, status.HTTP_201_CREATED)

    def test_listing_isolation_role_property_filters_pagination_and_unread_counts(self):
        # conv_as_owner: self.owner <-> self.participant on prop_public_1
        conv_as_owner = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )
        # conv_as_participant: self.other_owner <-> self.owner on other_owner_prop
        conv_as_participant = Conversation.objects.create(
            owner=self.other_owner,
            participant=self.owner,
            property=self.other_owner_prop,
        )
        # Unrelated conversation (self.other_owner <-> self.other_user)
        Conversation.objects.create(
            owner=self.other_owner,
            participant=self.other_user,
            property=self.other_owner_prop,
        )

        t0 = timezone.now() - timedelta(minutes=10)
        t1 = timezone.now() - timedelta(minutes=5)
        t2 = timezone.now() - timedelta(minutes=2)

        # In conv_as_owner: participant sends 2 messages, owner sends 1 message; owner_last_read_at = t0
        conv_as_owner.owner_last_read_at = t0
        conv_as_owner.last_message_at = t2
        conv_as_owner.last_message_preview = "Second from participant"
        conv_as_owner.save()

        m1 = Message.objects.create(
            conversation=conv_as_owner, sender=self.participant, body="First unread"
        )
        Message.objects.filter(pk=m1.pk).update(created_at=t1)
        m2 = Message.objects.create(
            conversation=conv_as_owner, sender=self.owner, body="Owner reply"
        )
        Message.objects.filter(pk=m2.pk).update(created_at=t1 + timedelta(seconds=10))
        m3 = Message.objects.create(
            conversation=conv_as_owner, sender=self.participant, body="Second unread"
        )
        Message.objects.filter(pk=m3.pk).update(created_at=t2)

        # In conv_as_participant: other_owner sends 1 message; participant_last_read_at = None
        m4 = Message.objects.create(
            conversation=conv_as_participant,
            sender=self.other_owner,
            body="Welcome to Other Villa",
        )
        conv_as_participant.last_message_at = m4.created_at
        conv_as_participant.last_message_preview = "Welcome to Other Villa"
        conv_as_participant.save()

        # self.owner sees only their 2 conversations, with accurate unread counts & roles
        self.client.force_authenticate(user=self.owner)
        res_all = self.client.get(self.list_url)
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(res_all.data["count"], 2)

        by_id = {row["id"]: row for row in res_all.data["results"]}
        self.assertEqual(by_id[str(conv_as_owner.id)]["role"], "owner")
        self.assertEqual(by_id[str(conv_as_owner.id)]["unread_count"], 2)
        self.assertEqual(by_id[str(conv_as_owner.id)]["counterpart"]["id"], str(self.participant.id))
        self.assertNotIn("email", by_id[str(conv_as_owner.id)]["counterpart"])

        self.assertEqual(by_id[str(conv_as_participant.id)]["role"], "participant")
        self.assertEqual(by_id[str(conv_as_participant.id)]["unread_count"], 1)
        self.assertEqual(by_id[str(conv_as_participant.id)]["counterpart"]["id"], str(self.other_owner.id))

        # role=owner filter
        res_owner_only = self.client.get(self.list_url, {"role": "owner"})
        self.assertEqual(res_owner_only.data["count"], 1)
        self.assertEqual(res_owner_only.data["results"][0]["id"], str(conv_as_owner.id))

        # role=participant filter
        res_part_only = self.client.get(self.list_url, {"role": "participant"})
        self.assertEqual(res_part_only.data["count"], 1)
        self.assertEqual(res_part_only.data["results"][0]["id"], str(conv_as_participant.id))

        # property_id filter
        res_prop_filter = self.client.get(
            self.list_url, {"property_id": str(self.prop_public_1.id)}
        )
        self.assertEqual(res_prop_filter.data["count"], 1)

        # Pagination (page_size=1)
        res_page_1 = self.client.get(self.list_url, {"page": 1, "page_size": 1})
        res_page_2 = self.client.get(self.list_url, {"page": 2, "page_size": 1})
        self.assertEqual(res_page_1.data["count"], 2)
        self.assertEqual(len(res_page_1.data["results"]), 1)
        self.assertIsNotNone(res_page_1.data["next"])
        self.assertEqual(len(res_page_2.data["results"]), 1)
        self.assertNotEqual(
            res_page_1.data["results"][0]["id"],
            res_page_2.data["results"][0]["id"],
        )

        # Verify participant's unread_count (participant has never read -> 1 message from owner)
        self.client.force_authenticate(user=self.participant)
        res_part = self.client.get(self.list_url)
        self.assertEqual(res_part.data["count"], 1)
        self.assertEqual(res_part.data["results"][0]["unread_count"], 1)

    def test_concurrent_initiation_recovers_from_integrity_error_without_duplicates(self):
        # Simulate another concurrent request inserting the row right before create()
        winning_conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )

        original_filter = Conversation.objects.filter

        def simulate_race_filter(*args, **kwargs):
            qs = original_filter(*args, **kwargs)
            return qs

        with patch.object(
            Conversation.objects,
            "create",
            side_effect=IntegrityError("duplicate key value violates unique constraint"),
        ):
            # Force the initial pre-check to miss, then create() hits IntegrityError,
            # and recovery fetches winning_conv.
            with patch(
                "apps.chat.services.conversation_service._with_unread_annotation",
                side_effect=[
                    Conversation.objects.none(),  # first pre-check misses (race window)
                    original_filter(pk=winning_conv.pk),  # post-IntegrityError hydration
                ],
            ):
                conv, created = get_or_create_conversation(
                    actor=self.participant,
                    property_id=self.prop_public_1.id,
                )

        self.assertFalse(created)
        self.assertEqual(conv.id, winning_conv.id)
        self.assertEqual(Conversation.objects.count(), 1)

    def test_nonexistent_property_returns_404(self):
        self.client.force_authenticate(user=self.participant)
        res = self.client.post(
            self.list_url, {"property_id": str(uuid.uuid4())}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_and_participant_can_retrieve_conversation_detail_and_unrelated_rejected(self):
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )
        detail_url = reverse("chat:conversation-detail", kwargs={"pk": conv.id})

        # Unauthenticated -> 401
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Unrelated authenticated user -> 403
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_403_FORBIDDEN)

        # Owner -> 200
        self.client.force_authenticate(user=self.owner)
        res_owner = self.client.get(detail_url)
        self.assertEqual(res_owner.status_code, status.HTTP_200_OK)
        self.assertEqual(res_owner.data["data"]["id"], str(conv.id))
        self.assertEqual(res_owner.data["data"]["role"], "owner")
        self.assertEqual(res_owner.data["data"]["counterpart"]["id"], str(self.participant.id))
        self.assertNotIn("email", res_owner.data["data"]["counterpart"])
        self.assertNotIn("phone_number", res_owner.data["data"]["counterpart"])

        # Participant -> 200
        self.client.force_authenticate(user=self.participant)
        res_part = self.client.get(detail_url)
        self.assertEqual(res_part.status_code, status.HTTP_200_OK)
        self.assertEqual(res_part.data["data"]["role"], "participant")
        self.assertEqual(res_part.data["data"]["counterpart"]["id"], str(self.owner.id))

        # Nonexistent or malformed UUID -> 404
        missing_url = reverse("chat:conversation-detail", kwargs={"pk": uuid.uuid4()})
        self.assertEqual(self.client.get(missing_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.get("/api/v1/chat/conversations/not-a-uuid/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_message_history_access_chronological_order_pagination_and_read_immutability(self):
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )
        messages_url = reverse("chat:conversation-messages", kwargs={"pk": conv.id})

        # Empty conversation returns valid empty paginated result
        self.client.force_authenticate(user=self.participant)
        res_empty = self.client.get(messages_url)
        self.assertEqual(res_empty.status_code, status.HTTP_200_OK)
        self.assertEqual(res_empty.data["count"], 0)
        self.assertEqual(res_empty.data["results"], [])

        # Create 3 messages with distinct timestamps
        t1 = timezone.now() - timedelta(minutes=10)
        t2 = timezone.now() - timedelta(minutes=5)
        t3 = timezone.now() - timedelta(minutes=1)

        m1 = Message.objects.create(
            conversation=conv, sender=self.participant, body="First message"
        )
        Message.objects.filter(pk=m1.pk).update(created_at=t1)
        m2 = Message.objects.create(
            conversation=conv, sender=self.owner, body="Second message"
        )
        Message.objects.filter(pk=m2.pk).update(created_at=t2)
        m3 = Message.objects.create(
            conversation=conv, sender=self.participant, body="Third message"
        )
        Message.objects.filter(pk=m3.pk).update(created_at=t3)

        # Unauthenticated -> 401
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(messages_url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Unrelated user -> 403
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(self.client.get(messages_url).status_code, status.HTTP_403_FORBIDDEN)

        # Owner retrieves chronological oldest-first messages; sender excludes email/phone
        self.client.force_authenticate(user=self.owner)
        res_all = self.client.get(messages_url)
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(res_all.data["count"], 3)
        self.assertEqual(
            [m["body"] for m in res_all.data["results"]],
            ["First message", "Second message", "Third message"],
        )
        first_msg = res_all.data["results"][0]
        self.assertEqual(
            set(first_msg.keys()),
            {
                "id",
                "sender",
                "body",
                "created_at",
                "edited_at",
                "deleted_at",
                "is_edited",
                "is_deleted",
            },
        )
        self.assertEqual(set(first_msg["sender"].keys()), {"id", "full_name", "profile_image"})

        # Pagination works (page_size=2)
        res_p1 = self.client.get(messages_url, {"page": 1, "page_size": 2})
        res_p2 = self.client.get(messages_url, {"page": 2, "page_size": 2})
        self.assertEqual(len(res_p1.data["results"]), 2)
        self.assertIsNotNone(res_p1.data["next"])
        self.assertEqual([m["body"] for m in res_p2.data["results"]], ["Third message"])

        # Participant also retrieves messages
        self.client.force_authenticate(user=self.participant)
        res_part = self.client.get(messages_url)
        self.assertEqual(res_part.status_code, status.HTTP_200_OK)
        self.assertEqual(res_part.data["count"], 3)

        # Read timestamps remain untouched after fetching detail & history
        self.client.get(reverse("chat:conversation-detail", kwargs={"pk": conv.id}))
        conv.refresh_from_db()
        self.assertIsNone(conv.owner_last_read_at)
        self.assertIsNone(conv.participant_last_read_at)

    def test_send_message_by_owner_and_participant_validations_and_preview_updates(self):
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )
        messages_url = reverse("chat:conversation-messages", kwargs={"pk": conv.id})

        # Unauthenticated -> 401
        self.assertEqual(
            self.client.post(messages_url, {"body": "Hi"}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Unrelated user -> 403
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(
            self.client.post(messages_url, {"body": "Hi"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Blank & whitespace-only rejected -> 400
        self.client.force_authenticate(user=self.participant)
        for bad_body in ["", "   ", "\n\t  "]:
            res_bad = self.client.post(messages_url, {"body": bad_body}, format="json")
            self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Oversized (4001 chars) rejected -> 400
        res_too_long = self.client.post(
            messages_url, {"body": "a" * 4001}, format="json"
        )
        self.assertEqual(res_too_long.status_code, status.HTTP_400_BAD_REQUEST)

        # 4000 chars accepted -> 201; spoofed sender ignored; preview updated; read timestamp unchanged
        body_4000 = "x" * 4000
        res_part = self.client.post(
            messages_url,
            {"body": body_4000, "sender": str(self.owner.id), "sender_id": str(self.owner.id)},
            format="json",
        )
        self.assertEqual(res_part.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_part.data["data"]["sender"]["id"], str(self.participant.id))
        self.assertEqual(len(res_part.data["data"]["body"]), 4000)

        conv.refresh_from_db()
        self.assertIsNotNone(conv.last_message_at)
        self.assertEqual(len(conv.last_message_preview), 255)
        self.assertIsNone(conv.participant_last_read_at)
        self.assertIsNone(conv.owner_last_read_at)

        # Owner sends reply -> 201; preview updated; owner_last_read_at remains None
        self.client.force_authenticate(user=self.owner)
        res_owner = self.client.post(
            messages_url, {"body": "Hello!\nYes, it is available."}, format="json"
        )
        self.assertEqual(res_owner.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_owner.data["data"]["sender"]["id"], str(self.owner.id))

        conv.refresh_from_db()
        self.assertEqual(conv.last_message_preview, "Hello! Yes, it is available.")
        self.assertIsNone(conv.owner_last_read_at)

    def test_send_message_transaction_rollback_preserves_consistency(self):
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )

        with patch.object(
            Conversation,
            "save",
            side_effect=RuntimeError("Simulated DB failure during preview update"),
        ):
            with self.assertRaises(RuntimeError):
                send_message(
                    sender=self.participant,
                    conversation_id=conv.id,
                    body="Should roll back",
                )

        conv.refresh_from_db()
        self.assertEqual(Message.objects.filter(conversation=conv).count(), 0)
        self.assertIsNone(conv.last_message_at)
        self.assertEqual(conv.last_message_preview, "")

    def test_mark_conversation_read_and_unread_count_updates(self):
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )
        messages_url = reverse("chat:conversation-messages", kwargs={"pk": conv.id})
        read_url = reverse("chat:conversation-mark-read", kwargs={"pk": conv.id})
        detail_url = reverse("chat:conversation-detail", kwargs={"pk": conv.id})

        # Unrelated user cannot mark read -> 403
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(
            self.client.post(read_url, {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Participant sends 2 messages -> owner has unread_count=2, participant has unread_count=0
        self.client.force_authenticate(user=self.participant)
        self.client.post(messages_url, {"body": "Msg 1"}, format="json")
        self.client.post(messages_url, {"body": "Msg 2"}, format="json")

        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.client.get(detail_url).data["data"]["unread_count"], 2)

        # Owner marks read -> updates ONLY owner_last_read_at, unread_count becomes 0
        res_read_1 = self.client.post(read_url, {}, format="json")
        self.assertEqual(res_read_1.status_code, status.HTTP_200_OK)
        self.assertEqual(res_read_1.data["data"]["unread_count"], 0)

        conv.refresh_from_db()
        first_owner_read = conv.owner_last_read_at
        self.assertIsNotNone(first_owner_read)
        self.assertIsNone(conv.participant_last_read_at)

        # Repeated mark-read is safe and idempotent
        res_read_2 = self.client.post(read_url, {}, format="json")
        self.assertEqual(res_read_2.status_code, status.HTTP_200_OK)
        self.assertEqual(res_read_2.data["data"]["unread_count"], 0)
        conv.refresh_from_db()
        second_owner_read = conv.owner_last_read_at
        self.assertGreaterEqual(second_owner_read, first_owner_read)

        # Owner sends reply -> participant has unread_count=1; participant marks read -> updates ONLY participant_last_read_at
        self.client.post(messages_url, {"body": "Owner reply"}, format="json")
        self.client.force_authenticate(user=self.participant)
        self.assertEqual(self.client.get(detail_url).data["data"]["unread_count"], 1)

        res_part_read = self.client.post(read_url, {}, format="json")
        self.assertEqual(res_part_read.status_code, status.HTTP_200_OK)
        self.assertEqual(res_part_read.data["data"]["unread_count"], 0)

        conv.refresh_from_db()
        self.assertIsNotNone(conv.participant_last_read_at)
        self.assertEqual(conv.owner_last_read_at, second_owner_read)

    def test_send_message_scoped_throttling_enforced_while_get_unthrottled(self):
        cache.clear()
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.prop_public_1,
        )
        messages_url = reverse("chat:conversation-messages", kwargs={"pk": conv.id})
        self.client.force_authenticate(user=self.participant)

        with patch.object(ScopedRateThrottle, "get_rate", return_value="2/minute"):
            self.assertEqual(
                self.client.post(messages_url, {"body": "1"}, format="json").status_code,
                status.HTTP_201_CREATED,
            )
            self.assertEqual(
                self.client.post(messages_url, {"body": "2"}, format="json").status_code,
                status.HTTP_201_CREATED,
            )
            res_throttled = self.client.post(
                messages_url, {"body": "3"}, format="json"
            )
            self.assertEqual(res_throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

            # GET history remains unthrottled
            self.assertEqual(
                self.client.get(messages_url).status_code,
                status.HTTP_200_OK,
            )
        cache.clear()
