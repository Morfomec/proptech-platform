from datetime import timedelta
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, QuerySet
from django.utils import timezone

from apps.chat.consumers import conversation_group_name
from apps.chat.models import Conversation, Message
from apps.chat.serializers.conversation import ChatMessageSerializer
from apps.chat.services.exceptions import (
    ConversationNotFoundError,
    ConversationPermissionError,
    ConversationValidationError,
)
from apps.leasing.models import Application, Tenancy
from apps.listings.services.listing_service import get_public_listings_queryset
from apps.properties.models import Property

User = get_user_model()
logger = logging.getLogger(__name__)
MESSAGE_EDIT_DELETE_WINDOW = timedelta(minutes=15)


def _broadcast_conversation_event(*, conversation_id, event_type: str, payload: dict) -> None:
    try:
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(
            conversation_group_name(conversation_id),
            {
                "type": event_type,
                "payload": payload,
            },
        )
    except Exception:
        logger.warning(
            "Failed to broadcast %s event for conversation %s",
            event_type,
            conversation_id,
        )


def _broadcast_chat_message(*, conversation_id, payload: dict) -> None:
    _broadcast_conversation_event(
        conversation_id=conversation_id,
        event_type="chat.message",
        payload=payload,
    )


def _broadcast_chat_message_updated(*, conversation_id, payload: dict) -> None:
    _broadcast_conversation_event(
        conversation_id=conversation_id,
        event_type="chat.message_updated",
        payload=payload,
    )


def _broadcast_chat_message_deleted(*, conversation_id, payload: dict) -> None:
    _broadcast_conversation_event(
        conversation_id=conversation_id,
        event_type="chat.message_deleted",
        payload=payload,
    )


def _broadcast_chat_read(*, conversation_id, payload: dict) -> None:
    _broadcast_conversation_event(
        conversation_id=conversation_id,
        event_type="chat.read",
        payload=payload,
    )


def _with_unread_annotation(queryset: QuerySet[Conversation], *, user) -> QuerySet[Conversation]:
    owner_unread_q = Q(owner=user) & ~Q(messages__sender=user) & (
        Q(owner_last_read_at__isnull=True)
        | Q(messages__created_at__gt=F("owner_last_read_at"))
    )
    participant_unread_q = Q(participant=user) & ~Q(messages__sender=user) & (
        Q(participant_last_read_at__isnull=True)
        | Q(messages__created_at__gt=F("participant_last_read_at"))
    )
    return (
        queryset.select_related(
            "owner",
            "owner__profile",
            "participant",
            "participant__profile",
            "property",
        )
        .prefetch_related("property__images")
        .annotate(
            unread_count=Count(
                "messages",
                filter=owner_unread_q | participant_unread_q,
                distinct=True,
            )
        )
    )


@transaction.atomic
def get_or_create_conversation(
    *,
    actor,
    property_id,
    participant_id=None,
) -> tuple[Conversation, bool]:
    """
    Create or reuse a Conversation identified by (owner, participant, property).

    - If `actor` does not own the property, `actor` is the participant and the owner
      is resolved strictly from `Property.owner`. New inquiries require the property
      to be publicly discoverable under existing listing visibility rules (or have an
      existing Application/Tenancy), while existing conversations remain reusable.
    - If `actor` owns the property, `participant_id` is required and must correspond
      to an active user with an existing Application or Tenancy on that property.
    """
    if not actor or not getattr(actor, "is_authenticated", False) or not getattr(actor, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    property_obj = (
        Property.objects.select_related("owner")
        .filter(pk=property_id)
        .first()
    )
    if property_obj is None:
        raise ConversationNotFoundError("Property not found.")

    owner = property_obj.owner

    if actor.id != owner.id:
        if participant_id is not None and str(participant_id) != str(actor.id):
            raise ConversationPermissionError(
                "You cannot initiate a conversation on behalf of another user."
            )
        participant = actor

        existing = (
            _with_unread_annotation(
                Conversation.objects.filter(
                    owner=owner,
                    participant=participant,
                    property=property_obj,
                ),
                user=actor,
            )
            .first()
        )
        if existing is not None:
            return existing, False

        is_publicly_visible = get_public_listings_queryset().filter(
            property=property_obj
        ).exists()
        has_existing_relationship = (
            Application.objects.filter(
                listing__property=property_obj,
                applicant=participant,
            ).exists()
            or Tenancy.objects.filter(
                property=property_obj,
                tenant=participant,
            ).exists()
        )
        if not is_publicly_visible and not has_existing_relationship:
            raise ConversationValidationError(
                {"property_id": "This property is not currently available for inquiries."}
            )
    else:
        if participant_id is None:
            raise ConversationValidationError(
                {
                    "participant_id": (
                        "Target participant_id is required when the property owner initiates a conversation."
                    )
                }
            )
        if str(participant_id) == str(owner.id):
            raise ConversationValidationError(
                {"participant_id": "You cannot start a conversation with yourself."}
            )

        participant = User.objects.filter(pk=participant_id, is_active=True).first()
        if participant is None:
            raise ConversationNotFoundError("Target participant user not found.")

        has_relationship = (
            Application.objects.filter(
                listing__property=property_obj,
                applicant=participant,
            ).exists()
            or Tenancy.objects.filter(
                property=property_obj,
                tenant=participant,
            ).exists()
        )
        if not has_relationship:
            raise ConversationPermissionError(
                "Owners can only initiate conversations with users who have an application or tenancy for this property."
            )

        existing = (
            _with_unread_annotation(
                Conversation.objects.filter(
                    owner=owner,
                    participant=participant,
                    property=property_obj,
                ),
                user=actor,
            )
            .first()
        )
        if existing is not None:
            return existing, False

    created = False
    try:
        with transaction.atomic():
            conv = Conversation.objects.create(
                owner=owner,
                participant=participant,
                property=property_obj,
            )
            created = True
    except IntegrityError:
        conv = Conversation.objects.filter(
            owner=owner,
            participant=participant,
            property=property_obj,
        ).first()
        if conv is None:
            raise

    hydrated = _with_unread_annotation(
        Conversation.objects.filter(pk=conv.pk),
        user=actor,
    ).get()
    return hydrated, created


def list_user_conversations(
    *,
    user,
    role: str | None = None,
    property_id=None,
) -> QuerySet[Conversation]:
    """
    Return conversations where `user` is either owner or participant,
    ordered by most recent activity (newest last_message_at first, nulls last),
    then most recently created.
    """
    if role == "owner":
        qs = Conversation.objects.filter(owner=user)
    elif role == "participant":
        qs = Conversation.objects.filter(participant=user)
    else:
        qs = Conversation.objects.filter(Q(owner=user) | Q(participant=user))

    if property_id is not None:
        qs = qs.filter(property_id=property_id)

    return _with_unread_annotation(qs, user=user).order_by(
        F("last_message_at").desc(nulls_last=True),
        "-created_at",
    )


def get_conversation_for_user(*, user, conversation_id) -> Conversation:
    """
    Retrieve a single Conversation by ID if `user` is its owner or participant.
    Does not mutate read timestamps or unread counts.
    """
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    conversation = _with_unread_annotation(
        Conversation.objects.filter(pk=conversation_id),
        user=user,
    ).first()
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if user.id not in (conversation.owner_id, conversation.participant_id):
        raise ConversationPermissionError(
            "You do not have permission to access this conversation."
        )

    return conversation


def get_conversation_messages(*, user, conversation_id) -> QuerySet[Message]:
    """
    Return chronological (oldest-first) messages for a Conversation accessible
    by `user`. Does not mutate read timestamps or unread counts.
    """
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    conversation = (
        Conversation.objects.only("id", "owner_id", "participant_id")
        .filter(pk=conversation_id)
        .first()
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if user.id not in (conversation.owner_id, conversation.participant_id):
        raise ConversationPermissionError(
            "You do not have permission to access this conversation."
        )

    return (
        Message.objects.filter(conversation_id=conversation.id)
        .select_related("sender", "sender__profile")
        .order_by("created_at", "id")
    )


@transaction.atomic
def send_message(*, sender, conversation_id, body: str) -> Message:
    """
    Create a Message in `conversation_id` from `sender` and atomically update
    the Conversation's `last_message_at` and `last_message_preview` without
    modifying either user's read timestamp.
    """
    if not sender or not getattr(sender, "is_authenticated", False) or not getattr(sender, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    if body is None or not str(body).strip():
        raise ConversationValidationError({"body": "Message body cannot be empty."})

    if len(body) > Message.MAX_BODY_LENGTH:
        raise ConversationValidationError(
            {"body": f"Message body cannot exceed {Message.MAX_BODY_LENGTH} characters."}
        )

    conversation = (
        Conversation.objects.select_for_update()
        .filter(pk=conversation_id)
        .first()
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if sender.id not in (conversation.owner_id, conversation.participant_id):
        raise ConversationPermissionError(
            "You do not have permission to send messages in this conversation."
        )

    message = Message.objects.create(
        conversation=conversation,
        sender=sender,
        body=body,
    )

    preview = " ".join(body.split())[:255]
    conversation.last_message_at = message.created_at
    conversation.last_message_preview = preview
    conversation.save(
        update_fields=["last_message_at", "last_message_preview", "updated_at"]
    )

    hydrated_message = (
        Message.objects.select_related("sender", "sender__profile")
        .get(pk=message.pk)
    )
    serialized = ChatMessageSerializer(hydrated_message).data
    broadcast_payload = {
        "id": serialized["id"],
        "conversation_id": str(conversation.id),
        "sender": serialized["sender"],
        "body": serialized["body"],
        "created_at": serialized["created_at"],
        "edited_at": serialized["edited_at"],
        "deleted_at": serialized["deleted_at"],
        "is_edited": serialized["is_edited"],
        "is_deleted": serialized["is_deleted"],
    }
    transaction.on_commit(
        lambda cid=conversation.id, p=broadcast_payload: _broadcast_chat_message(
            conversation_id=cid,
            payload=p,
        )
    )
    return hydrated_message


def _is_latest_message(conversation: Conversation, message: Message) -> bool:
    return not (
        Message.objects.filter(conversation=conversation)
        .filter(
            Q(created_at__gt=message.created_at)
            | Q(created_at=message.created_at, id__gt=message.id)
        )
        .exists()
    )


@transaction.atomic
def edit_message(*, sender, conversation_id, message_id, body: str) -> Message:
    """
    Edit a non-deleted Message authored by `sender`, update `edited_at` and
    `conversation.last_message_preview` if it is the latest message, and
    broadcast `chat.message_updated` after commit.
    """
    if not sender or not getattr(sender, "is_authenticated", False) or not getattr(sender, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    if body is None or not str(body).strip():
        raise ConversationValidationError({"body": "Message body cannot be empty."})

    if len(body) > Message.MAX_BODY_LENGTH:
        raise ConversationValidationError(
            {"body": f"Message body cannot exceed {Message.MAX_BODY_LENGTH} characters."}
        )

    conversation = (
        Conversation.objects.select_for_update()
        .filter(pk=conversation_id)
        .first()
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if sender.id not in (conversation.owner_id, conversation.participant_id):
        raise ConversationPermissionError(
            "You do not have permission to access this conversation."
        )

    message = (
        Message.objects.select_for_update()
        .filter(pk=message_id, conversation=conversation)
        .first()
    )
    if message is None:
        raise ConversationNotFoundError("Message not found.")

    if message.sender_id != sender.id:
        raise ConversationPermissionError(
            "Only the original sender can edit this message."
        )

    if message.deleted_at is not None:
        raise ConversationValidationError(
            {"message": "Deleted messages cannot be edited."}
        )

    if timezone.now() - message.created_at > MESSAGE_EDIT_DELETE_WINDOW:
        raise ConversationValidationError(
            {"message": "Messages can only be edited within 15 minutes of sending."}
        )

    message.body = body
    message.edited_at = timezone.now()
    message.save()

    if _is_latest_message(conversation, message):
        conversation.last_message_preview = " ".join(body.split())[:255]
        conversation.save(update_fields=["last_message_preview", "updated_at"])

    hydrated_message = (
        Message.objects.select_related("sender", "sender__profile")
        .get(pk=message.pk)
    )
    serialized = ChatMessageSerializer(hydrated_message).data
    broadcast_payload = {
        "id": serialized["id"],
        "conversation_id": str(conversation.id),
        "sender": serialized["sender"],
        "body": serialized["body"],
        "created_at": serialized["created_at"],
        "edited_at": serialized["edited_at"],
        "deleted_at": serialized["deleted_at"],
        "is_edited": serialized["is_edited"],
        "is_deleted": serialized["is_deleted"],
        "last_message_preview": conversation.last_message_preview,
    }
    transaction.on_commit(
        lambda cid=conversation.id, p=broadcast_payload: _broadcast_chat_message_updated(
            conversation_id=cid,
            payload=p,
        )
    )
    return hydrated_message


@transaction.atomic
def delete_message(*, sender, conversation_id, message_id) -> Message:
    """
    Soft-delete a Message for everyone authored by `sender`, clearing its body,
    updating `conversation.last_message_preview` if it is the latest message,
    and broadcasting `chat.message_deleted` after commit.
    """
    if not sender or not getattr(sender, "is_authenticated", False) or not getattr(sender, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    conversation = (
        Conversation.objects.select_for_update()
        .filter(pk=conversation_id)
        .first()
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if sender.id not in (conversation.owner_id, conversation.participant_id):
        raise ConversationPermissionError(
            "You do not have permission to access this conversation."
        )

    message = (
        Message.objects.select_for_update()
        .filter(pk=message_id, conversation=conversation)
        .first()
    )
    if message is None:
        raise ConversationNotFoundError("Message not found.")

    if message.sender_id != sender.id:
        raise ConversationPermissionError(
            "Only the original sender can delete this message."
        )

    if message.deleted_at is None:
        if timezone.now() - message.created_at > MESSAGE_EDIT_DELETE_WINDOW:
            raise ConversationValidationError(
                {"message": "Messages can only be deleted within 15 minutes of sending."}
            )
        message.deleted_at = timezone.now()
        message.body = ""
        message.save()

        if _is_latest_message(conversation, message):
            conversation.last_message_preview = "This message was deleted"
            conversation.save(update_fields=["last_message_preview", "updated_at"])

        hydrated_message = (
            Message.objects.select_related("sender", "sender__profile")
            .get(pk=message.pk)
        )
        serialized = ChatMessageSerializer(hydrated_message).data
        broadcast_payload = {
            "id": serialized["id"],
            "conversation_id": str(conversation.id),
            "sender": serialized["sender"],
            "body": serialized["body"],
            "created_at": serialized["created_at"],
            "edited_at": serialized["edited_at"],
            "deleted_at": serialized["deleted_at"],
            "is_edited": serialized["is_edited"],
            "is_deleted": serialized["is_deleted"],
            "last_message_preview": conversation.last_message_preview,
        }
        transaction.on_commit(
            lambda cid=conversation.id, p=broadcast_payload: _broadcast_chat_message_deleted(
                conversation_id=cid,
                payload=p,
            )
        )
        return hydrated_message

    return (
        Message.objects.select_related("sender", "sender__profile")
        .get(pk=message.pk)
    )


@transaction.atomic
def mark_conversation_read(*, user, conversation_id) -> Conversation:
    """
    Update only the authenticated user's read timestamp (`owner_last_read_at` or
    `participant_last_read_at`) using a server-generated timestamp.
    """
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        raise ConversationPermissionError("Authenticated active user required.")

    conversation = (
        Conversation.objects.select_for_update()
        .filter(pk=conversation_id)
        .first()
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if user.id not in (conversation.owner_id, conversation.participant_id):
        raise ConversationPermissionError(
            "You do not have permission to access this conversation."
        )

    now = timezone.now()
    if user.id == conversation.owner_id:
        conversation.owner_last_read_at = now
        conversation.save(update_fields=["owner_last_read_at", "updated_at"])
        reader_role = "owner"
    else:
        conversation.participant_last_read_at = now
        conversation.save(update_fields=["participant_last_read_at", "updated_at"])
        reader_role = "participant"

    read_payload = {
        "conversation_id": str(conversation.id),
        "reader": {
            "id": str(user.id),
            "role": reader_role,
        },
        "last_read_at": now.isoformat(),
    }
    transaction.on_commit(
        lambda cid=conversation.id, p=read_payload: _broadcast_chat_read(
            conversation_id=cid,
            payload=p,
        )
    )

    return _with_unread_annotation(
        Conversation.objects.filter(pk=conversation.pk),
        user=user,
    ).get()

