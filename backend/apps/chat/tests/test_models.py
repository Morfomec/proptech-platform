import uuid
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.chat.models import Conversation, ConversationContext, Message
from apps.leasing.models import (
    Application,
    ApplicationStatus,
    Tenancy,
    TenancyStatus,
)
from apps.listings.models import Listing, ListingStatus
from apps.properties.models import Property, PropertyCategory, PropertyType

User = get_user_model()


class ConversationModelTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="One",
            is_active=True,
            is_owner=True,
        )
        self.other_owner = User.objects.create_user(
            email="other_owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="Two",
            is_active=True,
            is_owner=True,
        )
        self.participant_a = User.objects.create_user(
            email="tenant_a@example.com",
            password="securepassword123",
            first_name="Tenant",
            last_name="A",
            is_active=True,
        )
        self.participant_b = User.objects.create_user(
            email="tenant_b@example.com",
            password="securepassword123",
            first_name="Tenant",
            last_name="B",
            is_active=True,
        )
        self.property_1 = self._create_property(self.owner, title="Green Valley 101")
        self.property_2 = self._create_property(self.owner, title="Skyline Studio 202")
        self.other_property = self._create_property(
            self.other_owner, title="Other Owner Villa"
        )

    def _create_property(self, owner, *, title):
        return Property.objects.create(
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
        )

    def test_create_conversation_success_and_base_model_fields(self):
        now = timezone.now()
        conv = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_a,
            property=self.property_1,
            last_message_at=now,
            last_message_preview="Hello, is this available?",
        )

        self.assertIsInstance(conv.id, uuid.UUID)
        self.assertIsNotNone(conv.created_at)
        self.assertIsNotNone(conv.updated_at)
        self.assertEqual(conv.owner, self.owner)
        self.assertEqual(conv.participant, self.participant_a)
        self.assertEqual(conv.property, self.property_1)
        self.assertEqual(conv.last_message_preview, "Hello, is this available?")
        self.assertIsNone(conv.owner_last_read_at)
        self.assertIsNone(conv.participant_last_read_at)

        prev_updated_at = conv.updated_at
        conv.owner_last_read_at = timezone.now()
        conv.save()
        self.assertGreaterEqual(conv.updated_at, prev_updated_at)

    def test_duplicate_conversation_prevented_at_db_level(self):
        Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_a,
            property=self.property_1,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.create(
                    owner=self.owner,
                    participant=self.participant_a,
                    property=self.property_1,
                )

    def test_different_properties_produce_different_conversations(self):
        conv1 = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_a,
            property=self.property_1,
        )
        conv2 = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_a,
            property=self.property_2,
        )

        self.assertNotEqual(conv1.id, conv2.id)
        self.assertEqual(
            Conversation.objects.filter(
                owner=self.owner, participant=self.participant_a
            ).count(),
            2,
        )

    def test_different_participants_produce_different_conversations(self):
        conv1 = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_a,
            property=self.property_1,
        )
        conv2 = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_b,
            property=self.property_1,
        )

        self.assertNotEqual(conv1.id, conv2.id)
        self.assertEqual(
            Conversation.objects.filter(
                owner=self.owner, property=self.property_1
            ).count(),
            2,
        )

    def test_invalid_owner_property_relationship_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            Conversation.objects.create(
                owner=self.other_owner,
                participant=self.participant_a,
                property=self.property_1,
            )

        self.assertIn("owner", ctx.exception.message_dict)

    def test_owner_cannot_be_their_own_participant(self):
        with self.assertRaises(ValidationError) as ctx:
            Conversation.objects.create(
                owner=self.owner,
                participant=self.owner,
                property=self.property_1,
            )

        self.assertIn("participant", ctx.exception.message_dict)

        # Also verify the database-level check constraint rejects self-chat
        # when bypassing model clean()/save().
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Conversation.objects.bulk_create(
                    [
                        Conversation(
                            owner=self.owner,
                            participant=self.owner,
                            property=self.property_1,
                        )
                    ]
                )

    def test_user_can_participate_in_different_roles_across_conversations(self):
        # self.owner is owner in conv_as_owner, and participant in conv_as_participant
        conv_as_owner = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant_a,
            property=self.property_1,
        )
        conv_as_participant = Conversation.objects.create(
            owner=self.other_owner,
            participant=self.owner,
            property=self.other_property,
        )

        self.assertEqual(conv_as_owner.owner, self.owner)
        self.assertEqual(conv_as_participant.participant, self.owner)
        self.assertEqual(self.owner.owner_conversations.count(), 1)
        self.assertEqual(self.owner.participant_conversations.count(), 1)


class ConversationContextModelTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="ctx_owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="One",
            is_active=True,
            is_owner=True,
        )
        self.other_owner = User.objects.create_user(
            email="ctx_other_owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="Two",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="ctx_tenant@example.com",
            password="securepassword123",
            first_name="Tenant",
            last_name="One",
            is_active=True,
        )
        self.other_participant = User.objects.create_user(
            email="ctx_other_tenant@example.com",
            password="securepassword123",
            first_name="Tenant",
            last_name="Two",
            is_active=True,
        )

        self.property_1 = self._create_property(self.owner, title="Green Valley 101")
        self.property_2 = self._create_property(self.owner, title="Skyline Studio 202")
        self.other_property = self._create_property(
            self.other_owner, title="Other Villa"
        )

        self.listing_1 = self._create_listing(self.property_1, title="Green Valley Offer")
        self.listing_2 = self._create_listing(self.property_2, title="Skyline Offer")
        self.other_listing = self._create_listing(self.other_property, title="Other Offer")

        self.application_1 = Application.objects.create(
            listing=self.listing_1,
            applicant=self.participant,
            status=ApplicationStatus.SUBMITTED,
        )
        self.other_prop_app = Application.objects.create(
            listing=self.listing_2,
            applicant=self.participant,
            status=ApplicationStatus.SUBMITTED,
        )
        self.other_participant_app = Application.objects.create(
            listing=self.listing_1,
            applicant=self.other_participant,
            status=ApplicationStatus.SUBMITTED,
        )
        self.other_owner_app = Application.objects.create(
            listing=self.other_listing,
            applicant=self.participant,
            status=ApplicationStatus.SUBMITTED,
        )

        self.tenancy_1 = Tenancy.objects.create(
            property=self.property_1,
            tenant=self.participant,
            application=self.application_1,
            start_date=date(2026, 12, 1),
            monthly_rent=Decimal("20000.00"),
            security_deposit=Decimal("40000.00"),
            status=TenancyStatus.PENDING,
        )
        self.other_prop_tenancy = Tenancy.objects.create(
            property=self.property_2,
            tenant=self.participant,
            start_date=date(2026, 12, 1),
            monthly_rent=Decimal("25000.00"),
            status=TenancyStatus.PENDING,
        )
        self.other_tenant_tenancy = Tenancy.objects.create(
            property=self.property_1,
            tenant=self.other_participant,
            start_date=date(2027, 1, 1),
            monthly_rent=Decimal("21000.00"),
            status=TenancyStatus.PENDING,
        )
        self.other_owner_tenancy = Tenancy.objects.create(
            property=self.other_property,
            tenant=self.participant,
            start_date=date(2026, 12, 1),
            monthly_rent=Decimal("30000.00"),
            status=TenancyStatus.PENDING,
        )

        self.conversation = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property_1,
        )

    def _create_property(self, owner, *, title):
        return Property.objects.create(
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
        )

    def _create_listing(self, prop, *, title):
        return Listing.objects.create(
            property=prop,
            title=title,
            monthly_rent=Decimal("20000.00"),
            security_deposit=Decimal("40000.00"),
            status=ListingStatus.PUBLISHED,
        )

    def test_valid_listing_context(self):
        ctx = ConversationContext.objects.create(
            conversation=self.conversation,
            listing=self.listing_1,
            title_snapshot=self.listing_1.title,
        )
        self.assertIsNotNone(ctx.id)
        self.assertEqual(ctx.listing, self.listing_1)
        self.assertIsNone(ctx.application)
        self.assertIsNone(ctx.tenancy)
        self.assertTrue(ctx.is_active)

    def test_valid_application_context(self):
        ctx = ConversationContext.objects.create(
            conversation=self.conversation,
            application=self.application_1,
            title_snapshot="Application for Green Valley",
        )
        self.assertEqual(ctx.application, self.application_1)
        self.assertIsNone(ctx.listing)
        self.assertIsNone(ctx.tenancy)

    def test_valid_tenancy_context(self):
        ctx = ConversationContext.objects.create(
            conversation=self.conversation,
            tenancy=self.tenancy_1,
            title_snapshot="Tenancy for Green Valley",
        )
        self.assertEqual(ctx.tenancy, self.tenancy_1)
        self.assertIsNone(ctx.listing)
        self.assertIsNone(ctx.application)

    def test_multiple_contexts_on_one_conversation(self):
        c1 = ConversationContext.objects.create(
            conversation=self.conversation,
            listing=self.listing_1,
            title_snapshot=self.listing_1.title,
        )
        c2 = ConversationContext.objects.create(
            conversation=self.conversation,
            application=self.application_1,
            title_snapshot="Application",
        )
        c3 = ConversationContext.objects.create(
            conversation=self.conversation,
            tenancy=self.tenancy_1,
            title_snapshot="Tenancy",
        )
        self.assertEqual(self.conversation.contexts.count(), 3)
        self.assertEqual({c1.id, c2.id, c3.id}, set(self.conversation.contexts.values_list("id", flat=True)))

    def test_reject_when_no_context_target_provided(self):
        with self.assertRaises(ValidationError):
            ConversationContext.objects.create(
                conversation=self.conversation,
                title_snapshot="Empty",
            )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationContext.objects.bulk_create(
                    [ConversationContext(conversation=self.conversation)]
                )

    def test_reject_when_multiple_context_targets_provided(self):
        with self.assertRaises(ValidationError):
            ConversationContext.objects.create(
                conversation=self.conversation,
                listing=self.listing_1,
                application=self.application_1,
            )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationContext.objects.bulk_create(
                    [
                        ConversationContext(
                            conversation=self.conversation,
                            listing=self.listing_1,
                            tenancy=self.tenancy_1,
                        )
                    ]
                )

    def test_reject_listing_belonging_to_another_property(self):
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                listing=self.listing_2,
            )
        self.assertIn("listing", ctx.exception.message_dict)

    def test_reject_application_with_mismatched_property_participant_or_owner(self):
        # Different property (same owner & participant)
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                application=self.other_prop_app,
            )
        self.assertIn("application", ctx.exception.message_dict)

        # Different participant (same property & owner)
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                application=self.other_participant_app,
            )
        self.assertIn("application", ctx.exception.message_dict)

        # Different owner & property
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                application=self.other_owner_app,
            )
        self.assertIn("application", ctx.exception.message_dict)

    def test_reject_tenancy_with_mismatched_property_participant_or_owner(self):
        # Different property
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                tenancy=self.other_prop_tenancy,
            )
        self.assertIn("tenancy", ctx.exception.message_dict)

        # Different tenant/participant
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                tenancy=self.other_tenant_tenancy,
            )
        self.assertIn("tenancy", ctx.exception.message_dict)

        # Different owner & property
        with self.assertRaises(ValidationError) as ctx:
            ConversationContext.objects.create(
                conversation=self.conversation,
                tenancy=self.other_owner_tenancy,
            )
        self.assertIn("tenancy", ctx.exception.message_dict)

    def test_duplicate_context_prevented_at_db_level(self):
        ConversationContext.objects.create(
            conversation=self.conversation,
            listing=self.listing_1,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationContext.objects.create(
                    conversation=self.conversation,
                    listing=self.listing_1,
                )

        ConversationContext.objects.create(
            conversation=self.conversation,
            application=self.application_1,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationContext.objects.create(
                    conversation=self.conversation,
                    application=self.application_1,
                )

        ConversationContext.objects.create(
            conversation=self.conversation,
            tenancy=self.tenancy_1,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationContext.objects.create(
                    conversation=self.conversation,
                    tenancy=self.tenancy_1,
                )

    def test_historical_context_retention_when_listing_closed_or_tenancy_ended(self):
        listing_ctx = ConversationContext.objects.create(
            conversation=self.conversation,
            listing=self.listing_1,
            title_snapshot=self.listing_1.title,
        )
        tenancy_ctx = ConversationContext.objects.create(
            conversation=self.conversation,
            tenancy=self.tenancy_1,
            title_snapshot="Tenancy v1",
        )

        # Closing listing retains context
        self.listing_1.status = ListingStatus.CLOSED
        self.listing_1.save(update_fields=["status", "updated_at"])
        listing_ctx.refresh_from_db()
        self.assertEqual(listing_ctx.listing_id, self.listing_1.id)
        self.assertEqual(listing_ctx.title_snapshot, "Green Valley Offer")

        # Ending tenancy retains context
        self.tenancy_1.status = TenancyStatus.ENDED
        self.tenancy_1.save(update_fields=["status", "updated_at"])
        tenancy_ctx.refresh_from_db()
        self.assertEqual(tenancy_ctx.tenancy_id, self.tenancy_1.id)

        # Hard-deleting linked listing is blocked by PROTECT to preserve history
        with self.assertRaises(ProtectedError):
            self.listing_1.delete()


class MessageModelTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="msg_owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="One",
            is_active=True,
            is_owner=True,
        )
        self.other_owner = User.objects.create_user(
            email="msg_other_owner@example.com",
            password="securepassword123",
            first_name="Owner",
            last_name="Two",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="msg_tenant@example.com",
            password="securepassword123",
            first_name="Tenant",
            last_name="One",
            is_active=True,
        )
        self.unrelated_user = User.objects.create_user(
            email="msg_stranger@example.com",
            password="securepassword123",
            first_name="Stranger",
            last_name="User",
            is_active=True,
        )
        self.property_1 = self._create_property(self.owner, title="Green Valley 101")
        self.other_property = self._create_property(
            self.other_owner, title="Other Villa"
        )
        self.conversation = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property_1,
        )

    def _create_property(self, owner, *, title):
        return Property.objects.create(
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
        )

    def test_owner_can_send_message_without_mutating_conversation_summary(self):
        msg = Message.objects.create(
            conversation=self.conversation,
            sender=self.owner,
            body="Welcome! Happy to answer any questions.",
        )
        self.assertIsInstance(msg.id, uuid.UUID)
        self.assertEqual(msg.sender, self.owner)
        self.assertEqual(msg.body, "Welcome! Happy to answer any questions.")

        self.conversation.refresh_from_db()
        self.assertIsNone(self.conversation.last_message_at)
        self.assertEqual(self.conversation.last_message_preview, "")

    def test_participant_can_send_message(self):
        msg = Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body="Is parking included?",
        )
        self.assertEqual(msg.sender, self.participant)
        self.assertEqual(self.conversation.messages.count(), 1)

    def test_unrelated_user_cannot_send_message(self):
        with self.assertRaises(ValidationError) as ctx:
            Message.objects.create(
                conversation=self.conversation,
                sender=self.unrelated_user,
                body="Unauthorized message",
            )
        self.assertIn("sender", ctx.exception.message_dict)

    def test_empty_and_whitespace_only_messages_rejected(self):
        for bad_body in ["", "   ", "\n\t  "]:
            with self.assertRaises(ValidationError) as ctx:
                Message.objects.create(
                    conversation=self.conversation,
                    sender=self.participant,
                    body=bad_body,
                )
            self.assertIn("body", ctx.exception.message_dict)

        # DB check constraint rejects empty string even when bypassing save()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Message.objects.bulk_create(
                    [
                        Message(
                            conversation=self.conversation,
                            sender=self.participant,
                            body="",
                        )
                    ]
                )

    def test_exact_max_length_4000_accepted(self):
        body_4000 = "a" * 4000
        msg = Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body=body_4000,
        )
        self.assertEqual(len(msg.body), 4000)

    def test_exceeding_max_length_4000_rejected(self):
        body_4001 = "a" * 4001
        with self.assertRaises(ValidationError) as ctx:
            Message.objects.create(
                conversation=self.conversation,
                sender=self.participant,
                body=body_4001,
            )
        self.assertIn("body", ctx.exception.message_dict)

        with self.assertRaises(DataError):
            with transaction.atomic():
                Message.objects.bulk_create(
                    [
                        Message(
                            conversation=self.conversation,
                            sender=self.participant,
                            body=body_4001,
                        )
                    ]
                )

    def test_sender_validation_when_user_has_different_roles(self):
        # self.owner is participant in other_conv, and cannot send in unrelated conv
        other_conv = Conversation.objects.create(
            owner=self.other_owner,
            participant=self.owner,
            property=self.other_property,
        )
        msg = Message.objects.create(
            conversation=other_conv,
            sender=self.owner,
            body="Asking about Other Villa as a prospective tenant.",
        )
        self.assertEqual(msg.sender, self.owner)
        self.assertEqual(other_conv.messages.count(), 1)

    def test_chronological_ordering_oldest_first(self):
        m1 = Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body="First",
        )
        m2 = Message.objects.create(
            conversation=self.conversation,
            sender=self.owner,
            body="Second",
        )
        m3 = Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body="Third",
        )

        ordered_bodies = list(
            self.conversation.messages.values_list("body", flat=True)
        )
        self.assertEqual(ordered_bodies, [m1.body, m2.body, m3.body])

    def test_deletion_policies_protect_sender_and_cascade_conversation(self):
        Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body="Persistent message",
        )

        with self.assertRaises(ProtectedError):
            self.participant.delete()

        conv_id = self.conversation.id
        self.conversation.delete()
        self.assertEqual(Message.objects.filter(conversation_id=conv_id).count(), 0)

    def test_updating_existing_message_to_whitespace_body_rejected_and_preserved(self):
        msg = Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body="Original valid message",
        )

        msg.body = "   \t\n  "
        with self.assertRaises(ValidationError) as ctx:
            msg.save()
        self.assertIn("body", ctx.exception.message_dict)

        msg.refresh_from_db()
        self.assertEqual(msg.body, "Original valid message")

    def test_updating_existing_message_to_unrelated_sender_rejected_and_preserved(self):
        msg = Message.objects.create(
            conversation=self.conversation,
            sender=self.participant,
            body="Original valid message",
        )

        msg.sender = self.unrelated_user
        with self.assertRaises(ValidationError) as ctx:
            msg.save()
        self.assertIn("sender", ctx.exception.message_dict)

        msg.refresh_from_db()
        self.assertEqual(msg.sender_id, self.participant.id)

    def test_unsaved_conversation_rejected_with_validation_error(self):
        unsaved_conv = Conversation(
            owner=self.other_owner,
            participant=self.participant,
            property=self.other_property,
        )

        with self.assertRaises(ValidationError) as ctx:
            Message.objects.create(
                conversation=unsaved_conv,
                sender=self.participant,
                body="Message for unsaved conversation",
            )
        self.assertIn("conversation", ctx.exception.message_dict)
        self.assertEqual(
            Message.objects.filter(conversation_id=unsaved_conv.id).count(), 0
        )

    def test_missing_conversation_uuid_rejected_with_validation_error(self):
        missing_conv_id = uuid.uuid4()

        with self.assertRaises(ValidationError) as ctx:
            Message.objects.create(
                conversation_id=missing_conv_id,
                sender=self.participant,
                body="Message for nonexistent conversation",
            )
        self.assertIn("conversation", ctx.exception.message_dict)
        self.assertEqual(
            Message.objects.filter(conversation_id=missing_conv_id).count(), 0
        )

