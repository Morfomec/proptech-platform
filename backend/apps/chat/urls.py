from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.chat.views import ConversationViewSet, WebSocketTicketView

app_name = "chat"

router = DefaultRouter()
router.register(
    r"chat/conversations",
    ConversationViewSet,
    basename="conversation",
)

urlpatterns = [
    path("chat/ws-ticket/", WebSocketTicketView.as_view(), name="ws-ticket"),
    *router.urls,
]

