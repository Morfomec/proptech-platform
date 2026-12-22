from django.core.exceptions import ValidationError


class ChatServiceError(Exception):
    """Base exception for chat service operations."""


class ConversationNotFoundError(ChatServiceError):
    """Raised when a target property, user, or conversation cannot be found."""


class ConversationPermissionError(ChatServiceError):
    """Raised when an actor is not permitted to initiate or access a conversation."""


class ConversationValidationError(ChatServiceError, ValidationError):
    """Raised when conversation initiation or query inputs violate domain rules."""

