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

from apps.chat.models import Conversation
from apps.chat.services import mark_conversation_read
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
class WebSocketReadReceiptTests(TransactionTestCase):
    def setUp(self):
        _fallback_store.clear()
        channel_layers._backends = {}

        self.owner = User.objects.create_user(
            email="ws_read_owner@example.com",
            password="securepassword123",
            first_name="Read",
            last_name="Owner",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="ws_read_part@example.com",
            password="securepassword123",
            first_name="Read",
            last_name="Participant",
            is_active=True,
        )
        self.outsider = User.objects.create_user(
            email="ws_read_outsider@example.com",
            password="securepassword123",
            first_name="Read",
            last_name="Outsider",
            is_active=True,
        )
        self.property_1 = Property.objects.create(
            owner=self.owner,
            title="WS Read Home 1",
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
            title="WS Read Home 2",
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

    def _mark_read_http(self, user, conversation_id):
        client = APIClient()
        client.force_authenticate(user=user)
        url = reverse("chat:conversation-mark-read", kwargs={"pk": conversation_id})
        return client.post(url, {}, format="json")

    def test_owner_and_participant_mark_read_broadcasts_isolated_and_minimal_payload(self):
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

            # 1. Owner marks read -> participant receives chat.read with role="owner"
            res_owner_read = await database_sync_to_async(self._mark_read_http)(
                self.owner, self.conversation_1.id
            )
            self.assertEqual(res_owner_read.status_code, status.HTTP_200_OK)

            part_event = json.loads(await part_comm.receive_from(timeout=2))
            owner_event = json.loads(await owner_comm.receive_from(timeout=2))
            self.assertEqual(part_event["type"], "chat.read")
            self.assertEqual(part_event, owner_event)

            payload = part_event["data"]
            self.assertEqual(
                set(payload.keys()),
                {"conversation_id", "reader", "last_read_at"},
            )
            self.assertEqual(payload["conversation_id"], str(self.conversation_1.id))
            self.assertEqual(set(payload["reader"].keys()), {"id", "role"})
            self.assertEqual(payload["reader"]["id"], str(self.owner.id))
            self.assertEqual(payload["reader"]["role"], "owner")

            # Verify only owner_last_read_at changed
            await database_sync_to_async(self.conversation_1.refresh_from_db)()
            self.assertIsNotNone(self.conversation_1.owner_last_read_at)
            self.assertIsNone(self.conversation_1.participant_last_read_at)
            owner_read_ts = self.conversation_1.owner_last_read_at

            # Other conversation must not receive conversation_1's read event
            self.assertTrue(await other_conv_comm.receive_nothing(timeout=0.2))

            # 2. Participant marks read -> owner receives chat.read with role="participant"
            res_part_read = await database_sync_to_async(self._mark_read_http)(
                self.participant, self.conversation_1.id
            )
            self.assertEqual(res_part_read.status_code, status.HTTP_200_OK)

            owner_event_2 = json.loads(await owner_comm.receive_from(timeout=2))
            part_event_2 = json.loads(await part_comm.receive_from(timeout=2))
            self.assertEqual(owner_event_2["type"], "chat.read")
            self.assertEqual(owner_event_2, part_event_2)
            self.assertEqual(owner_event_2["data"]["reader"]["id"], str(self.participant.id))
            self.assertEqual(owner_event_2["data"]["reader"]["role"], "participant")

            # Verify only participant_last_read_at changed; owner_last_read_at untouched
            await database_sync_to_async(self.conversation_1.refresh_from_db)()
            self.assertIsNotNone(self.conversation_1.participant_last_read_at)
            self.assertEqual(self.conversation_1.owner_last_read_at, owner_read_ts)

            # 3. Unauthorized user cannot trigger read broadcast
            res_outsider = await database_sync_to_async(self._mark_read_http)(
                self.outsider, self.conversation_1.id
            )
            self.assertEqual(res_outsider.status_code, status.HTTP_403_FORBIDDEN)
            self.assertTrue(await owner_comm.receive_nothing(timeout=0.2))

            await owner_comm.disconnect()
            await part_comm.disconnect()
            await other_conv_comm.disconnect()

        async_to_sync(_run)()

    def test_read_receipt_not_broadcast_before_commit_or_after_rollback(self):
        async def _run():
            part_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await part_comm.connect())[0])

            # 1. Not broadcast before outer transaction commits
            with patch(
                "apps.chat.services.conversation_service._broadcast_chat_read"
            ) as mock_broadcast:
                def _inside_tx():
                    with transaction.atomic():
                        mark_conversation_read(
                            user=self.owner,
                            conversation_id=self.conversation_1.id,
                        )
                        self.assertEqual(mock_broadcast.call_count, 0)

                await database_sync_to_async(_inside_tx)()
                self.assertEqual(mock_broadcast.call_count, 1)

            await database_sync_to_async(self.conversation_1.refresh_from_db)()
            committed_read_at = self.conversation_1.owner_last_read_at
            self.assertIsNotNone(committed_read_at)

            # 2. Not broadcast after rollback
            def _rolled_back():
                with patch.object(
                    Conversation,
                    "save",
                    side_effect=RuntimeError("Simulated failure"),
                ):
                    with self.assertRaises(RuntimeError):
                        mark_conversation_read(
                            user=self.owner,
                            conversation_id=self.conversation_1.id,
                        )

            await database_sync_to_async(_rolled_back)()
            self.assertTrue(await part_comm.receive_nothing(timeout=0.2))
            await database_sync_to_async(self.conversation_1.refresh_from_db)()
            self.assertEqual(self.conversation_1.owner_last_read_at, committed_read_at)

            await part_comm.disconnect()

        async_to_sync(_run)()

    def test_ws_client_cannot_spoof_read_receipt(self):
        async def _run():
            part_comm = await database_sync_to_async(self._ws)(
                self.conversation_1.id, self.participant
            )
            self.assertTrue((await part_comm.connect())[0])

            await part_comm.send_to(
                text_data=json.dumps(
                    {
                        "type": "chat.read",
                        "reader_id": str(self.owner.id),
                    }
                )
            )
            err_event = json.loads(await part_comm.receive_from(timeout=2))
            self.assertEqual(err_event["type"], "chat.error")
            close_msg = await part_comm.receive_output(timeout=2)
            self.assertEqual(close_msg["type"], "websocket.close")
            self.assertEqual(close_msg["code"], 4400)

            await database_sync_to_async(self.conversation_1.refresh_from_db)()
            self.assertIsNone(self.conversation_1.owner_last_read_at)
            self.assertIsNone(self.conversation_1.participant_last_read_at)

        async_to_sync(_run)()

    def test_channel_layer_failure_does_not_roll_back_committed_read_timestamp(self):
        with patch(
            "apps.chat.services.conversation_service.get_channel_layer",
            side_effect=RuntimeError("Redis channel layer unavailable"),
        ):
            res = self._mark_read_http(self.owner, self.conversation_1.id)

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.conversation_1.refresh_from_db()
        self.assertIsNotNone(self.conversation_1.owner_last_read_at)
        self.assertIsNone(self.conversation_1.participant_last_read_at)

    def test_reconnected_client_receives_subsequent_read_receipt(self):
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

            res = await database_sync_to_async(self._mark_read_http)(
                self.owner, self.conversation_1.id
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)

            event = json.loads(await comm2.receive_from(timeout=2))
            self.assertEqual(event["type"], "chat.read")
            self.assertEqual(event["data"]["reader"]["role"], "owner")

            await comm2.disconnect()

        async_to_sync(_run)()
