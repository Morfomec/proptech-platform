from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import channel_layers
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.chat.models import Conversation, Message
from apps.chat.services import send_message
from apps.chat.services.ws_ticket_service import _fallback_store, issue_ws_ticket
from apps.properties.models import Property, PropertyCategory, PropertyType
from config.asgi import application

User = get_user_model()


@override_settings(
    ALLOWED_HOSTS=["*"],
    CHANNEL_LAYERS={
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    },
)
class MessageEditAndDeleteTests(TransactionTestCase):
    def setUp(self):
        _fallback_store.clear()
        channel_layers._backends = {}

        self.owner = User.objects.create_user(
            email="edit_del_owner@example.com",
            password="securepassword123",
            first_name="Edit",
            last_name="Owner",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="edit_del_tenant@example.com",
            password="securepassword123",
            first_name="Edit",
            last_name="Tenant",
            is_active=True,
            is_tenant=True,
        )
        self.outsider = User.objects.create_user(
            email="edit_del_outsider@example.com",
            password="securepassword123",
            first_name="Out",
            last_name="Sider",
            is_active=True,
            is_tenant=True,
        )

        self.property = Property.objects.create(
            owner=self.owner,
            title="Edit Delete Test Villa",
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.VILLA,
            address_line_1="101 Test Lane",
            locality="Edappally",
            city="Kochi",
            district="Ernakulam",
            state="Kerala",
            pin_code="682001",
        )
        self.conversation = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property,
        )

    def _msg_url(self, message_id):
        return f"/api/v1/chat/conversations/{self.conversation.id}/messages/{message_id}/"

    def test_sender_can_edit_and_delete_latest_message_updates_preview(self):
        m1 = send_message(
            sender=self.participant,
            conversation_id=self.conversation.id,
            body="First message",
        )
        m2 = send_message(
            sender=self.owner,
            conversation_id=self.conversation.id,
            body="Second message",
        )

        client = APIClient()
        client.force_authenticate(user=self.owner)

        # Edit latest message -> updates last_message_preview and preserves created_at
        res = client.patch(
            self._msg_url(m2.id),
            {"body": "Second message edited"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        self.assertEqual(data["body"], "Second message edited")
        self.assertTrue(data["is_edited"])
        self.assertIsNotNone(data["edited_at"])
        self.assertFalse(data["is_deleted"])

        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.last_message_preview, "Second message edited")
        m2.refresh_from_db()
        self.assertEqual(m2.body, "Second message edited")

        # Edit earlier message -> does NOT overwrite latest message preview
        client.force_authenticate(user=self.participant)
        res_m1 = client.patch(
            self._msg_url(m1.id),
            {"body": "First message edited"},
            format="json",
        )
        self.assertEqual(res_m1.status_code, status.HTTP_200_OK)
        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.last_message_preview, "Second message edited")

        # Delete latest message -> preview becomes "This message was deleted"
        client.force_authenticate(user=self.owner)
        del_res = client.delete(self._msg_url(m2.id))
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)
        del_data = del_res.data["data"]
        self.assertEqual(del_data["body"], "")
        self.assertTrue(del_data["is_deleted"])
        self.assertIsNotNone(del_data["deleted_at"])

        self.conversation.refresh_from_db()
        self.assertEqual(
            self.conversation.last_message_preview,
            "This message was deleted",
        )

    def test_permissions_and_validation_on_edit_and_delete(self):
        msg = send_message(
            sender=self.participant,
            conversation_id=self.conversation.id,
            body="Original text",
        )

        # Other party in conversation cannot edit or delete
        owner_client = APIClient()
        owner_client.force_authenticate(user=self.owner)
        self.assertEqual(
            owner_client.patch(
                self._msg_url(msg.id),
                {"body": "Hijacked"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            owner_client.delete(self._msg_url(msg.id)).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Outsider cannot edit or delete
        outsider_client = APIClient()
        outsider_client.force_authenticate(user=self.outsider)
        self.assertEqual(
            outsider_client.patch(
                self._msg_url(msg.id),
                {"body": "Outsider edit"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Sender cannot edit with whitespace-only body
        sender_client = APIClient()
        sender_client.force_authenticate(user=self.participant)
        self.assertEqual(
            sender_client.patch(
                self._msg_url(msg.id),
                {"body": "   "},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Delete message, then attempt to edit deleted message -> 400
        self.assertEqual(
            sender_client.delete(self._msg_url(msg.id)).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            sender_client.patch(
                self._msg_url(msg.id),
                {"body": "Edit after delete"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_cannot_edit_or_delete_message_after_15_minute_limit(self):
        msg = send_message(
            sender=self.participant,
            conversation_id=self.conversation.id,
            body="Aged message",
        )
        expired_time = timezone.now() - timedelta(minutes=16)
        Message.objects.filter(pk=msg.pk).update(created_at=expired_time)

        sender_client = APIClient()
        sender_client.force_authenticate(user=self.participant)

        edit_res = sender_client.patch(
            self._msg_url(msg.id),
            {"body": "Too late edit"},
            format="json",
        )
        self.assertEqual(edit_res.status_code, status.HTTP_400_BAD_REQUEST)

        del_res = sender_client.delete(self._msg_url(msg.id))
        self.assertEqual(del_res.status_code, status.HTTP_400_BAD_REQUEST)

        msg.refresh_from_db()
        self.assertEqual(msg.body, "Aged message")
        self.assertIsNone(msg.edited_at)
        self.assertIsNone(msg.deleted_at)

    def test_websocket_broadcasts_edit_and_delete_to_both_users(self):
        msg = send_message(
            sender=self.participant,
            conversation_id=self.conversation.id,
            body="Before WS edit",
        )

        async def _run():
            owner_ticket_res = await database_sync_to_async(issue_ws_ticket)(
                user=self.owner,
                conversation_id=str(self.conversation.id),
            )
            tenant_ticket_res = await database_sync_to_async(issue_ws_ticket)(
                user=self.participant,
                conversation_id=str(self.conversation.id),
            )
            owner_ticket = owner_ticket_res["ticket"]
            tenant_ticket = tenant_ticket_res["ticket"]
            owner_comm = WebsocketCommunicator(
                application,
                f"/ws/chat/{self.conversation.id}/?ticket={owner_ticket}",
                headers=[(b"origin", b"http://localhost")],
            )
            tenant_comm = WebsocketCommunicator(
                application,
                f"/ws/chat/{self.conversation.id}/?ticket={tenant_ticket}",
                headers=[(b"origin", b"http://localhost")],
            )
            ok1, _ = await owner_comm.connect()
            ok2, _ = await tenant_comm.connect()
            self.assertTrue(ok1)
            self.assertTrue(ok2)

            def _do_edit():
                client = APIClient()
                client.force_authenticate(user=self.participant)
                return client.patch(
                    self._msg_url(msg.id),
                    {"body": "After WS edit"},
                    format="json",
                )

            edit_resp = await database_sync_to_async(_do_edit)()
            self.assertEqual(edit_resp.status_code, status.HTTP_200_OK)

            owner_edit_evt = await owner_comm.receive_json_from(timeout=3)
            tenant_edit_evt = await tenant_comm.receive_json_from(timeout=3)
            self.assertEqual(owner_edit_evt["type"], "chat.message_updated")
            self.assertEqual(tenant_edit_evt["type"], "chat.message_updated")
            self.assertEqual(owner_edit_evt["data"]["body"], "After WS edit")
            self.assertTrue(owner_edit_evt["data"]["is_edited"])
            self.assertEqual(
                owner_edit_evt["data"]["last_message_preview"], "After WS edit"
            )

            def _do_delete():
                client = APIClient()
                client.force_authenticate(user=self.participant)
                return client.delete(self._msg_url(msg.id))

            del_resp = await database_sync_to_async(_do_delete)()
            self.assertEqual(del_resp.status_code, status.HTTP_200_OK)

            owner_del_evt = await owner_comm.receive_json_from(timeout=3)
            tenant_del_evt = await tenant_comm.receive_json_from(timeout=3)
            self.assertEqual(owner_del_evt["type"], "chat.message_deleted")
            self.assertEqual(tenant_del_evt["type"], "chat.message_deleted")
            self.assertTrue(owner_del_evt["data"]["is_deleted"])
            self.assertEqual(owner_del_evt["data"]["body"], "")
            self.assertEqual(
                owner_del_evt["data"]["last_message_preview"],
                "This message was deleted",
            )

            await owner_comm.disconnect()
            await tenant_comm.disconnect()

        async_to_sync(_run)()
