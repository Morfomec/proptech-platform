from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from apps.chat.models import Conversation
from apps.chat.serializers import (
    ChatMessageCreateSerializer,
    ChatMessageSerializer,
    ConversationCreateSerializer,
    ConversationListQuerySerializer,
    ConversationSummarySerializer,
    WebSocketTicketRequestSerializer,
    WebSocketTicketSerializer,
)
from apps.chat.services import (
    ConversationNotFoundError,
    ConversationPermissionError,
    ConversationValidationError,
    delete_message,
    edit_message,
    get_conversation_for_user,
    get_conversation_messages,
    get_or_create_conversation,
    issue_ws_ticket,
    list_user_conversations,
    mark_conversation_read,
    send_message,
)
from apps.core.pagination import StandardResultsSetPagination
from apps.core.schemas import ApiErrorResponseSerializer, success_envelope


@extend_schema_view(
    list=extend_schema(
        tags=["Chat"],
        summary="List conversations",
        description="Return paginated conversations where the authenticated user is owner or participant.",
        parameters=[ConversationListQuerySerializer],
        responses={
            200: ConversationSummarySerializer(many=True),
            400: ApiErrorResponseSerializer,
            401: ApiErrorResponseSerializer,
        },
    ),
    retrieve=extend_schema(
        tags=["Chat"],
        summary="Retrieve conversation detail",
        description="Return summary details for a single conversation accessible by the authenticated user.",
        responses={
            200: success_envelope("ConversationDetailResponse", ConversationSummarySerializer),
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    ),
    create=extend_schema(
        tags=["Chat"],
        summary="Create or reuse a conversation",
        description="Initiate a new conversation or return the existing conversation for (owner, participant, property).",
        request=ConversationCreateSerializer,
        responses={
            200: success_envelope("ConversationReuseResponse", ConversationSummarySerializer),
            201: success_envelope("ConversationCreateResponse", ConversationSummarySerializer),
            400: ApiErrorResponseSerializer,
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    ),
)
class ConversationViewSet(GenericViewSet):
    """
    Authenticated conversation initiation (create or reuse) and listing.
    """

    serializer_class = ConversationSummarySerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    lookup_value_regex = r"[0-9a-f-]{36}"
    throttle_scope = "chat_initiate"

    def get_throttles(self):
        if self.action == "create":
            self.throttle_scope = "chat_initiate"
            return [ScopedRateThrottle()]
        if (
            self.action == "messages" and self.request.method == "POST"
        ) or (
            self.action == "message_detail" and self.request.method == "PATCH"
        ):
            self.throttle_scope = "chat_message"
            return [ScopedRateThrottle()]
        return []

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        if not self.request.user.is_authenticated:
            return Conversation.objects.none()
        return list_user_conversations(user=self.request.user)

    @staticmethod
    def _translate_service_exception(exc):
        if isinstance(exc, ConversationNotFoundError):
            raise NotFound(str(exc)) from exc
        if isinstance(exc, ConversationPermissionError):
            raise PermissionDenied(str(exc)) from exc
        if isinstance(exc, (ConversationValidationError, DjangoValidationError)):
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc
        raise exc

    def create(self, request, *args, **kwargs):
        input_serializer = ConversationCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data

        try:
            conversation, created = get_or_create_conversation(
                actor=request.user,
                property_id=data["property_id"],
                participant_id=data.get("participant_id"),
            )
        except (
            ConversationNotFoundError,
            ConversationPermissionError,
            ConversationValidationError,
            DjangoValidationError,
        ) as exc:
            self._translate_service_exception(exc)

        output = ConversationSummarySerializer(
            conversation, context={"request": request}
        ).data
        return Response(
            {
                "success": True,
                "message": (
                    "Conversation created successfully."
                    if created
                    else "Existing conversation retrieved."
                ),
                "data": output,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def list(self, request, *args, **kwargs):
        filter_serializer = ConversationListQuerySerializer(data=request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        filters = filter_serializer.validated_data

        queryset = list_user_conversations(
            user=request.user,
            role=filters.get("role"),
            property_id=filters.get("property_id"),
        )

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "success": True,
                "message": "Data retrieved successfully.",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            conversation = get_conversation_for_user(
                user=request.user,
                conversation_id=kwargs["pk"],
            )
        except (
            ConversationNotFoundError,
            ConversationPermissionError,
            ConversationValidationError,
            DjangoValidationError,
        ) as exc:
            self._translate_service_exception(exc)

        output = ConversationSummarySerializer(
            conversation, context={"request": request}
        ).data
        return Response(
            {
                "success": True,
                "message": "Data retrieved successfully.",
                "data": output,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        methods=["GET"],
        tags=["Chat"],
        summary="List conversation messages",
        description="Return paginated messages for a conversation in chronological order (oldest first).",
        responses={
            200: ChatMessageSerializer(many=True),
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    )
    @extend_schema(
        methods=["POST"],
        tags=["Chat"],
        summary="Send a chat message",
        description="Send a message in a conversation as its owner or participant.",
        request=ChatMessageCreateSerializer,
        responses={
            201: success_envelope("ChatMessageCreateResponse", ChatMessageSerializer),
            400: ApiErrorResponseSerializer,
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    )
    @action(detail=True, methods=["get", "post"], url_path="messages")
    def messages(self, request, *args, **kwargs):
        if request.method == "POST":
            input_serializer = ChatMessageCreateSerializer(data=request.data)
            input_serializer.is_valid(raise_exception=True)

            try:
                message = send_message(
                    sender=request.user,
                    conversation_id=kwargs["pk"],
                    body=input_serializer.validated_data["body"],
                )
            except (
                ConversationNotFoundError,
                ConversationPermissionError,
                ConversationValidationError,
                DjangoValidationError,
            ) as exc:
                self._translate_service_exception(exc)

            output = ChatMessageSerializer(
                message, context={"request": request}
            ).data
            return Response(
                {
                    "success": True,
                    "message": "Message sent successfully.",
                    "data": output,
                },
                status=status.HTTP_201_CREATED,
            )

        try:
            queryset = get_conversation_messages(
                user=request.user,
                conversation_id=kwargs["pk"],
            )
        except (
            ConversationNotFoundError,
            ConversationPermissionError,
            ConversationValidationError,
            DjangoValidationError,
        ) as exc:
            self._translate_service_exception(exc)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = ChatMessageSerializer(
                page, many=True, context={"request": request}
            )
            return self.get_paginated_response(serializer.data)

        serializer = ChatMessageSerializer(
            queryset, many=True, context={"request": request}
        )
        return Response(
            {
                "success": True,
                "message": "Data retrieved successfully.",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["Chat"],
        summary="Mark conversation as read",
        description="Update the authenticated user's read timestamp for this conversation.",
        request=None,
        responses={
            200: success_envelope("ConversationReadResponse", ConversationSummarySerializer),
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    )
    @action(detail=True, methods=["post"], url_path="read")
    def mark_read(self, request, *args, **kwargs):
        try:
            conversation = mark_conversation_read(
                user=request.user,
                conversation_id=kwargs["pk"],
            )
        except (
            ConversationNotFoundError,
            ConversationPermissionError,
            ConversationValidationError,
            DjangoValidationError,
        ) as exc:
            self._translate_service_exception(exc)

        output = ConversationSummarySerializer(
            conversation, context={"request": request}
        ).data
        return Response(
            {
                "success": True,
                "message": "Conversation marked as read.",
                "data": output,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        methods=["PATCH"],
        tags=["Chat"],
        summary="Edit a message",
        description="Edit a non-deleted message sent by the authenticated user.",
        request=ChatMessageCreateSerializer,
        responses={
            200: success_envelope("ChatMessageEditResponse", ChatMessageSerializer),
            400: ApiErrorResponseSerializer,
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
            429: ApiErrorResponseSerializer,
        },
    )
    @extend_schema(
        methods=["DELETE"],
        tags=["Chat"],
        summary="Delete a message for everyone",
        description="Soft-delete a message sent by the authenticated user for both conversation participants.",
        responses={
            200: success_envelope("ChatMessageDeleteResponse", ChatMessageSerializer),
            400: ApiErrorResponseSerializer,
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    )
    @action(
        detail=True,
        methods=["patch", "delete"],
        url_path=r"messages/(?P<message_id>[0-9a-f-]{36})",
    )
    def message_detail(self, request, pk=None, message_id=None):
        """
        Edit (`PATCH`) or delete for everyone (`DELETE`) a specific message
        belonging to the authenticated sender in this conversation.
        """
        if request.method == "PATCH":
            serializer = ChatMessageCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            try:
                message = edit_message(
                    sender=request.user,
                    conversation_id=pk,
                    message_id=message_id,
                    body=serializer.validated_data["body"],
                )
            except (
                ConversationNotFoundError,
                ConversationPermissionError,
                ConversationValidationError,
                DjangoValidationError,
            ) as exc:
                self._translate_service_exception(exc)

            output = ChatMessageSerializer(message, context={"request": request}).data
            return Response(
                {
                    "success": True,
                    "message": "Message updated successfully.",
                    "data": output,
                },
                status=status.HTTP_200_OK,
            )

        try:
            message = delete_message(
                sender=request.user,
                conversation_id=pk,
                message_id=message_id,
            )
        except (
            ConversationNotFoundError,
            ConversationPermissionError,
            ConversationValidationError,
            DjangoValidationError,
        ) as exc:
            self._translate_service_exception(exc)

        output = ChatMessageSerializer(message, context={"request": request}).data
        return Response(
            {
                "success": True,
                "message": "Message deleted successfully.",
                "data": output,
            },
            status=status.HTTP_200_OK,
        )


class WebSocketTicketView(APIView):
    """
    Issue a short-lived (30s), single-use opaque Redis ticket for WebSocket
    authentication (`POST /api/v1/chat/ws-ticket/`).
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat_ws_ticket"

    @extend_schema(
        tags=["Chat"],
        summary="Issue WebSocket authentication ticket",
        description="Generate a single-use 30-second opaque ticket for authenticating a WebSocket connection.",
        request=WebSocketTicketRequestSerializer,
        responses={
            201: success_envelope("WebSocketTicketResponse", WebSocketTicketSerializer),
            400: ApiErrorResponseSerializer,
            401: ApiErrorResponseSerializer,
            403: ApiErrorResponseSerializer,
            404: ApiErrorResponseSerializer,
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = WebSocketTicketRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)

        try:
            ticket_data = issue_ws_ticket(
                user=request.user,
                conversation_id=serializer.validated_data.get("conversation_id"),
            )
        except (
            ConversationNotFoundError,
            ConversationPermissionError,
            ConversationValidationError,
            DjangoValidationError,
        ) as exc:
            ConversationViewSet._translate_service_exception(exc)

        return Response(
            {
                "success": True,
                "message": "WebSocket ticket issued.",
                "data": ticket_data,
            },
            status=status.HTTP_201_CREATED,
        )

