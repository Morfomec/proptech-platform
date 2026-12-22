import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import redis
from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from apps.chat.models import Conversation
from apps.chat.services.ws_ticket_service import (
    WS_TICKET_TTL_SECONDS,
    _fallback_store,
    consume_ws_ticket,
    issue_ws_ticket,
)
from apps.properties.models import Property, PropertyCategory, PropertyType
from config.asgi import application

User = get_user_model()


@override_settings(ALLOWED_HOSTS=["*"])
class WebSocketAuthTests(TransactionTestCase):
    def setUp(self):
        _fallback_store.clear()
        self.api_client = APIClient()
        self.ticket_url = reverse("chat:ws-ticket")

        self.owner = User.objects.create_user(
            email="ws_owner@example.com",
            password="securepassword123",
            first_name="WS",
            last_name="Owner",
            is_active=True,
            is_owner=True,
        )
        self.participant = User.objects.create_user(
            email="ws_participant@example.com",
            password="securepassword123",
            first_name="WS",
            last_name="Participant",
            is_active=True,
        )
        self.outsider = User.objects.create_user(
            email="ws_outsider@example.com",
            password="securepassword123",
            first_name="WS",
            last_name="Outsider",
            is_active=True,
        )
        self.property_1 = Property.objects.create(
            owner=self.owner,
            title="WS Test Residence",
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
            title="WS Test Studio",
            category=PropertyCategory.RESIDENTIAL,
            property_type=PropertyType.STUDIO_APARTMENT,
            address_line_1="20 Main Road",
            locality="Indiranagar",
            city="Bengaluru",
            district="Bengaluru Urban",
            state="Karnataka",
            pin_code="560038",
        )
        self.conversation = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property_1,
        )
        self.other_conversation = Conversation.objects.create(
            owner=self.owner,
            participant=self.participant,
            property=self.property_2,
        )

    def tearDown(self):
        _fallback_store.clear()

    def _ws(self, path: str) -> WebsocketCommunicator:
        return WebsocketCommunicator(
            application,
            path,
            headers=[(b"origin", b"http://localhost")],
        )

    def test_unauthenticated_cannot_obtain_ticket(self):
        res = self.api_client.post(self.ticket_url, {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_user_obtains_ticket_and_connects_single_use(self):
        self.api_client.force_authenticate(user=self.participant)
        res = self.api_client.post(
            self.ticket_url,
            {"conversation_id": str(self.conversation.id)},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        ticket = res.data["data"]["ticket"]
        self.assertTrue(len(ticket) >= 32)
        self.assertEqual(res.data["data"]["expires_in"], WS_TICKET_TTL_SECONDS)

        async def _connect_twice():
            comm1 = self._ws(f"/ws/chat/{self.conversation.id}/?ticket={ticket}")
            connected1, _ = await comm1.connect()
            self.assertTrue(connected1)
            await comm1.disconnect()

            # Reusing the same ticket must fail
            comm2 = self._ws(f"/ws/chat/{self.conversation.id}/?ticket={ticket}")
            connected2, _ = await comm2.connect()
            self.assertFalse(connected2)

        async_to_sync(_connect_twice)()

    def test_expired_ticket_rejected(self):
        base_time = 1000.0
        with patch("apps.chat.services.ws_ticket_service.time.monotonic", return_value=base_time):
            with patch("apps.chat.services.ws_ticket_service._get_redis_client", return_value=None):
                ticket_data = issue_ws_ticket(
                    user=self.participant,
                    conversation_id=self.conversation.id,
                )

        # Advance time past 30s TTL
        with patch(
            "apps.chat.services.ws_ticket_service.time.monotonic",
            return_value=base_time + WS_TICKET_TTL_SECONDS + 1.0,
        ):
            with patch("apps.chat.services.ws_ticket_service._get_redis_client", return_value=None):
                async def _connect_expired():
                    comm = self._ws(
                        f"/ws/chat/{self.conversation.id}/?ticket={ticket_data['ticket']}"
                    )
                    connected, _ = await comm.connect()
                    self.assertFalse(connected)

                async_to_sync(_connect_expired)()

    def test_bound_ticket_cannot_be_used_for_different_conversation(self):
        ticket = issue_ws_ticket(
            user=self.participant,
            conversation_id=self.conversation.id,
        )["ticket"]

        async def _connect_other_conv():
            comm = self._ws(
                f"/ws/chat/{self.other_conversation.id}/?ticket={ticket}"
            )
            connected, _ = await comm.connect()
            self.assertFalse(connected)

        async_to_sync(_connect_other_conv)()

    def test_non_member_cannot_issue_bound_ticket_or_connect(self):
        # Non-member rejected on REST bound ticket
        self.api_client.force_authenticate(user=self.outsider)
        res = self.api_client.post(
            self.ticket_url,
            {"conversation_id": str(self.conversation.id)},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Unbound ticket for outsider cannot connect to conversation
        unbound_res = self.api_client.post(self.ticket_url, {}, format="json")
        self.assertEqual(unbound_res.status_code, status.HTTP_201_CREATED)
        ticket = unbound_res.data["data"]["ticket"]

        async def _connect_outsider():
            comm = self._ws(f"/ws/chat/{self.conversation.id}/?ticket={ticket}")
            connected, _ = await comm.connect()
            self.assertFalse(connected)

        async_to_sync(_connect_outsider)()

    def test_inactive_user_rejected(self):
        ticket = issue_ws_ticket(user=self.participant)["ticket"]
        self.participant.is_active = False
        self.participant.save(update_fields=["is_active", "updated_at"])

        async def _connect_inactive():
            comm = self._ws(f"/ws/chat/{self.conversation.id}/?ticket={ticket}")
            connected, _ = await comm.connect()
            self.assertFalse(connected)

        async_to_sync(_connect_inactive)()

    def test_invalid_conversation_uuid_and_jwt_query_param_rejected(self):
        ticket = issue_ws_ticket(user=self.participant)["ticket"]
        access_token = str(RefreshToken.for_user(self.participant).access_token)

        async def _checks():
            # Invalid UUID rejected
            comm_bad_uuid = self._ws(f"/ws/chat/not-a-uuid/?ticket={ticket}")
            connected_bad, _ = await comm_bad_uuid.connect()
            self.assertFalse(connected_bad)

            # JWT in query param rejected (never accepted)
            comm_jwt = self._ws(
                f"/ws/chat/{self.conversation.id}/?token={access_token}"
            )
            connected_jwt, _ = await comm_jwt.connect()
            self.assertFalse(connected_jwt)

        async_to_sync(_checks)()

    def test_atomic_ticket_consumption_concurrent(self):
        ticket = issue_ws_ticket(user=self.owner)["ticket"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(consume_ws_ticket, ticket=ticket)
            f2 = pool.submit(consume_ws_ticket, ticket=ticket)
            results = [f1.result(), f2.result()]

        valid_results = [r for r in results if r is not None]
        self.assertEqual(len(valid_results), 1)
        self.assertEqual(valid_results[0]["user_id"], str(self.owner.id))

    def test_redis_getdel_used_when_redis_client_configured(self):
        class FakeRedis:
            def __init__(self):
                self.store = {}

            def set(self, key, value, ex=None):
                self.store[key] = value

            def getdel(self, key):
                return self.store.pop(key, None)

            def close(self):
                pass

        fake = FakeRedis()
        with patch("apps.chat.services.ws_ticket_service._get_redis_client", return_value=fake):
            issued = issue_ws_ticket(user=self.owner)
            first = consume_ws_ticket(ticket=issued["ticket"])
            second = consume_ws_ticket(ticket=issued["ticket"])

        self.assertIsNotNone(first)
        self.assertEqual(first["user_id"], str(self.owner.id))
        self.assertIsNone(second)
        self.assertEqual(fake.store, {})

    def test_existing_http_chat_routes_remain_functional(self):
        self.api_client.force_authenticate(user=self.participant)
        res = self.api_client.get(reverse("chat:conversation-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 2)

    @override_settings(ALLOWED_HOSTS=["localhost"])
    def test_origin_validation_rejects_missing_or_disallowed_and_allows_valid(self):
        t1 = issue_ws_ticket(user=self.participant, conversation_id=self.conversation.id)["ticket"]
        t2 = issue_ws_ticket(user=self.participant, conversation_id=self.conversation.id)["ticket"]
        t3 = issue_ws_ticket(user=self.participant, conversation_id=self.conversation.id)["ticket"]

        async def _checks():
            # 1. Missing Origin header rejected
            comm_no_origin = WebsocketCommunicator(
                application,
                f"/ws/chat/{self.conversation.id}/?ticket={t1}",
            )
            self.assertFalse((await comm_no_origin.connect())[0])

            # 2. Disallowed Origin rejected
            comm_bad_origin = WebsocketCommunicator(
                application,
                f"/ws/chat/{self.conversation.id}/?ticket={t2}",
                headers=[(b"origin", b"https://evil.example.com")],
            )
            self.assertFalse((await comm_bad_origin.connect())[0])

            # 3. Allowed application Origin connects
            comm_good_origin = WebsocketCommunicator(
                application,
                f"/ws/chat/{self.conversation.id}/?ticket={t3}",
                headers=[(b"origin", b"http://localhost")],
            )
            connected, _ = await comm_good_origin.connect()
            self.assertTrue(connected)
            await comm_good_origin.disconnect()

        async_to_sync(_checks)()

    def test_malformed_and_corrupted_tickets_rejected(self):
        valid_ticket = issue_ws_ticket(
            user=self.participant,
            conversation_id=self.conversation.id,
        )["ticket"]

        async def _checks():
            # Missing / empty ticket
            for path in (
                f"/ws/chat/{self.conversation.id}/",
                f"/ws/chat/{self.conversation.id}/?ticket=",
                f"/ws/chat/{self.conversation.id}/?ticket={'x' * 300}",
                f"/ws/chat/{self.conversation.id}/?ticket={valid_ticket}&ticket={valid_ticket}",
            ):
                comm = self._ws(path)
                self.assertFalse((await comm.connect())[0])

        async_to_sync(_checks)()

        # Corrupted JSON or missing user_id in Redis payload fails closed
        class CorruptedRedis:
            def __init__(self, raw_value):
                self.raw_value = raw_value

            def getdel(self, key):
                return self.raw_value

            def close(self):
                pass

        for bad_raw in ("{not-json", json.dumps({"conversation_id": str(self.conversation.id)})):
            with patch(
                "apps.chat.services.ws_ticket_service._get_redis_client",
                return_value=CorruptedRedis(bad_raw),
            ):
                self.assertIsNone(consume_ws_ticket(ticket="opaque-ticket-value"))

    def test_redis_errors_fail_closed_without_authenticating(self):
        class FailingRedis:
            def set(self, key, value, ex=None):
                raise redis.ConnectionError("Redis unavailable")

            def getdel(self, key):
                raise redis.ConnectionError("Redis unavailable")

            def close(self):
                pass

        with patch(
            "apps.chat.services.ws_ticket_service._get_redis_client",
            return_value=FailingRedis(),
        ):
            with self.assertRaises(redis.ConnectionError):
                issue_ws_ticket(user=self.participant, conversation_id=self.conversation.id)

            async def _connect_with_redis_error():
                comm = self._ws(f"/ws/chat/{self.conversation.id}/?ticket=some-opaque-ticket")
                connected, _ = await comm.connect()
                self.assertFalse(connected)

            async_to_sync(_connect_with_redis_error)()

    def test_ws_ticket_issuance_throttling(self):
        cache.clear()
        self.api_client.force_authenticate(user=self.participant)
        with patch.object(ScopedRateThrottle, "get_rate", return_value="2/minute"):
            self.assertEqual(
                self.api_client.post(self.ticket_url, {}, format="json").status_code,
                status.HTTP_201_CREATED,
            )
            self.assertEqual(
                self.api_client.post(self.ticket_url, {}, format="json").status_code,
                status.HTTP_201_CREATED,
            )
            throttled = self.api_client.post(self.ticket_url, {}, format="json")
            self.assertEqual(throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        cache.clear()

