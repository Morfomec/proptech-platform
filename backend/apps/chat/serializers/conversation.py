from rest_framework import serializers

from apps.chat.models import Conversation, Message


class ConversationCreateSerializer(serializers.Serializer):
    property_id = serializers.UUIDField(required=True)
    participant_id = serializers.UUIDField(required=False, allow_null=True)


class ConversationListQuerySerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=["owner", "participant"],
        required=False,
    )
    property_id = serializers.UUIDField(required=False)


class ConversationPropertySummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    title = serializers.CharField(read_only=True)
    locality = serializers.CharField(read_only=True)
    city = serializers.CharField(read_only=True)
    primary_image_url = serializers.SerializerMethodField()

    def get_primary_image_url(self, obj) -> str | None:
        images = list(obj.images.all())
        if not images:
            return None
        primary = next((img for img in images if img.is_primary), images[0])
        image_url = primary.image_url
        if not image_url:
            return None
        request = self.context.get("request")
        if request and not str(image_url).startswith(("http://", "https://")):
            return request.build_absolute_uri(image_url)
        return image_url


class ConversationCounterpartSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    full_name = serializers.SerializerMethodField()
    profile_image = serializers.SerializerMethodField()

    def get_full_name(self, obj) -> str:
        full = f"{obj.first_name} {obj.last_name}".strip()
        return full or "User"

    def get_profile_image(self, obj) -> str | None:
        profile = getattr(obj, "profile", None)
        if not profile:
            return None
        return profile.profile_image or None


class ConversationSummarySerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    property = ConversationPropertySummarySerializer(read_only=True)
    counterpart = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            "id",
            "role",
            "property",
            "counterpart",
            "last_message_at",
            "last_message_preview",
            "unread_count",
            "created_at",
        ]
        read_only_fields = fields

    def _get_request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None)

    def get_role(self, obj) -> str:
        user = self._get_request_user()
        if user and obj.owner_id == user.id:
            return "owner"
        return "participant"

    def get_counterpart(self, obj) -> dict:
        user = self._get_request_user()
        target = obj.participant if (user and obj.owner_id == user.id) else obj.owner
        return ConversationCounterpartSerializer(target, context=self.context).data

    def get_unread_count(self, obj) -> int:
        return int(getattr(obj, "unread_count", 0) or 0)


class ChatMessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField(
        max_length=Message.MAX_BODY_LENGTH,
        trim_whitespace=False,
        allow_blank=False,
    )

    def validate_body(self, value: str) -> str:
        if not value or not value.strip():
            raise serializers.ValidationError("Message body cannot be empty.")
        return value


class ChatMessageSerializer(serializers.ModelSerializer):
    sender = ConversationCounterpartSerializer(read_only=True)
    body = serializers.SerializerMethodField()
    is_edited = serializers.SerializerMethodField()
    is_deleted = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = [
            "id",
            "sender",
            "body",
            "created_at",
            "edited_at",
            "deleted_at",
            "is_edited",
            "is_deleted",
        ]
        read_only_fields = fields

    def get_body(self, obj) -> str:
        if obj.deleted_at is not None:
            return ""
        return obj.body

    def get_is_edited(self, obj) -> bool:
        return obj.edited_at is not None and obj.deleted_at is None

    def get_is_deleted(self, obj) -> bool:
        return obj.deleted_at is not None


class WebSocketTicketRequestSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField(required=False, allow_null=True)


class WebSocketTicketSerializer(serializers.Serializer):
    ticket = serializers.CharField(read_only=True)
    expires_in = serializers.IntegerField(read_only=True)

