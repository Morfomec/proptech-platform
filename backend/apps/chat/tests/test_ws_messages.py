import json
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import channel_layers
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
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
class WebSocketMessageDeliveryTests(TransactionTestCase):
    def setUp(self):
        _fallback_store.clear()
        channel_layers._backends = {}

        self.owner = User.objects.create_user(
            email="ws_msg_owner@example.com",
            password="securepassword123",
            first_name="Msg",
            last_name="Owner",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="ws_msg_part@example.com",
            password="securepassword123",
            first_name="Msg",
            last_name="Participant",
            is_active=True,
        )
        self.outsider = User.objects.create_user(
            email="ws_msg_outsider@example.com",
            password="securepassword123",
            first_name="Msg",
            last_name="Outsider",
            is_active=True,
        )
        self.property_1 = Property.objects.create(
            owner=self.owner,
            title="WS Delivery Home 1",
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.APARTMENT,
            address_line_1="10 Main Road",
            locality="Indiranagar",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            pin_code="560038",
        )
        self.property_2 = Property.objects.create(
            owner=self.owner,
            title="WS Delivery Home 2",
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.STUDIO_APARTMENT,
            address_line_1="20 Main Road",
            locality="Indiranagar",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            pin_code="560038",
        )
        self.conversation_1 = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property_1,
        )
        self.conversation_2 = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property_2,
        )

    def tearDown(self):
        _fallback_store.clear()
        channel_layers._backends = {}

    def _ws(self, conversation_id, user):
        ticket = issue_ws_ticket(user=user, conversation_id=conversation_id)["ticket"]
        return WebsocketCommunicator(
            application,
            f"/ws/chat/{conversation_id}/?ticket={ticket}",
            headers=[(b"origin", b"http://localhost")],
        )

    def _post_message_http(self, user, conversation_id, body: str):
        client = APIClient()
        client.force_authenticate(user=user)
        url = reverse("chat:conversation-messages", kwargs={"pk": conversation_id})
        return client.post(url, {"body": body}, format="json")

    def test_authorized_members_connect_and_outsider_rejected(self):
        async def _run():
            owner_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.owner
            )
            part_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            outsider_ticket = await database_sync_to_async(
                lambda: issue_ws_ticket(user=self.outsider)["ticket"]
            )()
            outsider_comm = WebsocketCommunicator(
                application,
                f"/ws/chat/{self.conversation_1.id}/?ticket={outsider_ticket}",
                headers=[(b"origin", b"http://localhost")],
            )

            c_owner, _ = await owner_comm.connect()
            c_part, _ = await part_comm.connect()
            c_out, _ = await outsider_comm.connect()

            self.assertTrue(c_owner)
            self.assertTrue(c_part)
            self.assertFalse(c_out)

            await owner_comm.disconnect()
            await part_comm.disconnect()

        async_to_sync(_run)()

    def test_both_connected_participants_receive_persisted_message_and_isolated_by_conversation(self):
        async def _run():
            owner_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.owner
            )
            part_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            other_conv_comm = await database_sync_to_async(self._ws)(
                self.conversation_2.id, self.participant
            )

            self.assertTrue((await owner_comm.connect())[0])
            self.assertTrue((await part_comm.connect())[0])
            self.assertTrue((await other_conv_comm.connect())[0])

            res = await database_sync_to_async(self._post_message_http)(
                self.participant, self.conversation_1.id, "Hello via REST"
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

            owner_raw = await owner_comm.receive_from(timeout=2)
            part_raw = await part_comm.receive_from(timeout=2)

            owner_event = json.loads(owner_raw)
            part_event = json.loads(part_raw)

            self.assertEqual(owner_event["type"], "chat.message")
            self.assertEqual(part_event["type"], "chat.message")
            self.assertEqual(owner_event["data"], part_event["data"])

            payload = owner_event["data"]
            self.assertEqual(
                set(payload.keys()),
                {
                    "id",
                    "conversation_id",
                    "sender",
                    "body",
                    "created_at",
                    "edited_at",
                    "deleted_at",
                    "is_edited",
                    "is_deleted",
                },
            )
            self.assertEqual(payload["conversation_id"], str(self.conversation_1.id))
            self.assertEqual(payload["body"], "Hello via REST")
            self.assertEqual(
                set(payload["sender"].keys()),
                {"id", "full_name", "profile_image"},
            )
            self.assertEqual(payload["sender"]["id"], str(self.participant.id))
            self.assertNotIn("email", payload["sender"])
            self.assertNotIn("phone_number", payload["sender"])

            # Other conversation must not receive conversation_1's event
            self.assertTrue(await other_conv_comm.receive_nothing(timeout=0.2))

            await owner_comm.disconnect()
            await part_comm.disconnect()
            await other_conv_comm.disconnect()

        async_to_sync(_run)()

    def test_message_not_broadcast_before_commit_and_never_on_rollback(self):
        async def _run():
            owner_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.owner
            )
            self.assertTrue((await owner_comm.connect())[0])

            # 1. Inside an uncommitted transaction, nothing is broadcast before commit
            def _send_and_check_before_commit():
                with transaction.atomic():
                    send_message(
                        sender=self.participant,
                        conversation_id=self.conversation_1.id,
                        body="Wait for commit",
                    )
                    # Calling group_send hasn't happened yet because on_commit waits
                    return True

            with patch(
                "apps.chat.services.conversation_service._broadcast_chat_message"
            ) as mock_broadcast:
                def _inside_tx():
                    with transaction.atomic():
                        send_message(
                            sender=self.participant,
                            conversation_id=self.conversation_1.id,
                            body="Inside tx",
                        )
                        self.assertEqual(mock_broadcast.call_count, 0)

                await database_sync_to_async(_inside_tx)()
                self.assertEqual(mock_broadcast.call_count, 1)

            # 2. Rolled-back transaction never broadcasts
            def _rolled_back():
                with patch.object(
                    Conversation,
                    "save",
                    side_effect=RuntimeError("Simulated failure"),
                ):
                    with self.assertRaises(RuntimeError):
                        send_message(
                            sender=self.participant,
                            conversation_id=self.conversation_1.id,
                            body="Should roll back",
                        )

            await database_sync_to_async(_rolled_back)()
            self.assertTrue(await owner_comm.receive_nothing(timeout=0.2))
            self.assertFalse(
                await database_sync_to_async(
                    lambda: Message.objects.filter(body="Should roll back").exists()
                )()
            )

            await owner_comm.disconnect()

        async_to_sync(_run)()

    def test_disconnected_client_removed_from_group_and_ws_client_cannot_send_messages(self):
        async def _run():
            owner_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.owner
            )
            part_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await owner_comm.connect())[0])
            self.assertTrue((await part_comm.connect())[0])

            # Client attempting to send message directly over WS is rejected & closed
            await part_comm.send_to(
                text_data=json.dumps(
                    {
                        "type": "send_message",
                        "sender_id": str(self.owner.id),
                        "body": "Spoofed over WS",
                    }
                )
            )
            err_raw = await part_comm.receive_from(timeout=2)
            err_event = json.loads(err_raw)
            self.assertEqual(err_event["type"], "chat.error")
            close_msg = await part_comm.receive_output(timeout=2)
            self.assertEqual(close_msg["type"], "websocket.close")
            self.assertEqual(close_msg["code"], 4400)
            self.assertEqual(
                await database_sync_to_async(Message.objects.count)(),
                0,
            )

            # Disconnect owner cleanly, then send REST message -> no error for discarded channel
            await owner_comm.disconnect()
            res = await database_sync_to_async(self._post_message_http)(
                self.participant, self.conversation_1.id, "After disconnect"
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        async_to_sync(_run)()

    def test_channel_layer_failure_does_not_roll_back_committed_message(self):
        with patch(
            "apps.chat.services.conversation_service.get_channel_layer",
            side_effect=RuntimeError("Redis channel layer unavailable"),
        ):
            res = self._post_message_http(
                self.participant, self.conversation_1.id, "Persisted despite broadcast error"
            )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            Message.objects.filter(
                conversation=self.conversation_1,
                body="Persisted despite broadcast error",
            ).count(),
            1,
        )

    def test_malformed_json_binary_and_spoofed_chat_message_frames_rejected(self):
        async def _run():
            owner_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.owner
            )
            self.assertTrue((await owner_comm.connect())[0])

            # 1. Malformed JSON text frame
            comm1 = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await comm1.connect())[0])
            await comm1.send_to(text_data="{not-valid-json")
            err1 = json.loads(await comm1.receive_from(timeout=2))
            self.assertEqual(err1["type"], "chat.error")
            close1 = await comm1.receive_output(timeout=2)
            self.assertEqual(close1["code"], 4400)

            # 2. Binary frame
            comm2 = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await comm2.connect())[0])
            await comm2.send_to(bytes_data=b"\x00\x01\xff")
            err2 = json.loads(await comm2.receive_from(timeout=2))
            self.assertEqual(err2["type"], "chat.error")
            close2 = await comm2.receive_output(timeout=2)
            self.assertEqual(close2["code"], 4400)

            # 3. Spoofed chat.message event frame
            comm3 = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await comm3.connect())[0])
            await comm3.send_to(
                text_data=json.dumps(
                    {
                        "type": "chat.message",
                        "data": {"body": "Spoofed chat.message"},
                    }
                )
            )
            err3 = json.loads(await comm3.receive_from(timeout=2))
            self.assertEqual(err3["type"], "chat.error")
            close3 = await comm3.receive_output(timeout=2)
            self.assertEqual(close3["code"], 4400)

            self.assertTrue(await owner_comm.receive_nothing(timeout=0.2))
            self.assertEqual(await database_sync_to_async(Message.objects.count)(), 0)
            await owner_comm.disconnect()

        async_to_sync(_run)()

    def test_reconnected_client_receives_subsequent_messages(self):
        async def _run():
            comm1 = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await comm1.connect())[0])
            await comm1.disconnect()

            comm2 = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await comm2.connect())[0])

            res = await database_sync_to_async(self._post_message_http)(
                self.owner, self.conversation_1.id, "After reconnect"
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

            event = json.loads(await comm2.receive_from(timeout=2))
            self.assertEqual(event["type"], "chat.message")
            self.assertEqual(event["data"]["body"], "After reconnect")

            await comm2.disconnect()

        async_to_sync(_run)()

