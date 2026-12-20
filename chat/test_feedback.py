from datetime import timedelta
from uuid import uuid4

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from chat.models import Conversation, Message
from djangobnb_backend.asgi import application
from property.models import Reservation, Review, ReviewReport
from property.test_baseline import create_home


class FeedbackTests(TransactionTestCase):
    def setUp(self):
        self.home = create_home()
        self.host = self.home.landlord
        self.guest = User.objects.create_user(name="Guest", email="guest@example.test")
        self.third = User.objects.create_user(name="Third", email="third@example.test")
        self.api = APIClient()
        self.api.force_authenticate(self.guest)
        self.contact = f"/api/chat/contact/{self.host.pk}/"

    def test_room_access_and_retries(self):
        room = self.api.post(self.contact).json()["id"]
        self.assertEqual(self.api.post(self.contact).json()["id"], room)
        self.assertEqual(Conversation.objects.count(), 1)
        path = f"/api/chat/{room}/"
        body = {"body": "Hello!", "request_id": str(uuid4()), "created_by": self.third.pk,
                "recipient": self.third.pk}
        self.assertEqual(self.api.post(path, {"body": "  "}).status_code, 400)
        self.assertEqual(self.api.post(path, body, format="json").status_code, 201)
        self.assertEqual(self.api.post(path, body, format="json").status_code, 200)
        self.assertEqual(Message.objects.get().recipient, self.host)
        self.assertEqual(Message.objects.get().created_by, self.guest)
        self.api.force_authenticate(self.third)
        self.assertEqual(self.api.get("/api/chat/").json(), [])
        self.assertEqual(self.api.get(path).status_code, 404)
        self.assertEqual(self.api.post(path, body, format="json").status_code, 404)
        self.api.force_authenticate(self.host)
        self.assertEqual(self.api.get(path).json()["messages"][0]["body"], "Hello!")
        self.assertEqual(self.api.post(self.contact).status_code, 400)
        self.assertEqual(self.api.post(f"/api/chat/contact/{self.third.pk}/").status_code, 403)

    async def test_live_authorization_and_reconnect(self):
        from channels.db import database_sync_to_async

        room = await Conversation.objects.acreate()
        await room.participants.aadd(self.host, self.guest)

        async def join(user, allowed=True):
            token = AccessToken.for_user(user)
            socket = WebsocketCommunicator(application, f"/ws/chat/{room.pk}/", headers=[
                (b"origin", b"http://localhost:3000"),
                (b"cookie", f"session_access_token={token}".encode())])
            self.assertEqual((await socket.connect(timeout=5))[0], allowed)
            return socket

        outsider = await join(self.third, False)
        await outsider.disconnect()
        host = await join(self.host)
        guest = await join(self.guest)
        path = f"/api/chat/{room.pk}/"

        @database_sync_to_async
        def send(text):
            response = self.api.post(path, {"body": text, "request_id": str(uuid4())})
            self.assertEqual(response.status_code, 201)

        await send("One")
        for socket in [host, guest]:
            self.assertEqual(await socket.receive_json_from(timeout=5), {"type": "history.changed"})
        await host.disconnect()
        await send("Two")
        host = await join(self.host)
        self.api.force_authenticate(self.host)
        history = await database_sync_to_async(self.api.get)(path)
        self.assertEqual([m["body"] for m in history.json()["messages"]], ["One", "Two"])
        await guest.disconnect()
        await host.disconnect()

    def trip(self, offset, cancelled=False):
        start = self.home.today() + timedelta(days=offset)
        return Reservation.objects.create(
            property=self.home, created_by=self.guest, start_date=start,
            end_date=start + timedelta(days=2), guests=1, number_of_nights=2,
            nightly_rate=120, total_price=264, fee=24,
            cancelled_at=timezone.now() if cancelled else None)

    def test_eligibility_reports_and_moderation(self):
        root = "/api/properties/"
        detail = f"{root}{self.home.pk}/"
        def submit(trip, rating=5):
            return self.api.post(f"{root}reservations/{trip.pk}/review/",
                                 {"body": "A lovely stay.", "rating": rating})
        for trip in [self.trip(10), self.trip(-1), self.trip(-10, True)]:
            self.assertEqual(submit(trip).status_code, 400)
        past = self.trip(-20)
        self.api.force_authenticate(self.third)
        self.assertEqual(submit(past).status_code, 404)
        self.api.force_authenticate(self.guest)
        self.assertEqual(submit(past, 6).status_code, 400)
        self.assertEqual(submit(past).status_code, 201)
        self.assertEqual(submit(past).status_code, 409)
        self.assertEqual(submit(self.trip(-30), 3).status_code, 201)
        self.assertEqual(self.api.get(root).json()["data"][0]["rating"], 4)
        self.assertEqual(self.api.get(detail).json()["review_count"], 2)
        report = f"{root}reviews/{past.review.pk}/report/"
        self.api.force_authenticate(self.host)
        for status in [201, 200]:
            self.assertEqual(self.api.post(report, {"reason": "Please check"}).status_code, status)
        self.assertEqual(ReviewReport.objects.count(), 1)
        Review.objects.filter(pk=past.review.pk).update(hidden=True)
        self.assertEqual(self.api.get(root).json()["data"][0]["rating"], 3)
        self.assertEqual(len(self.api.get(detail).json()["reviews"]), 1)
        self.assertEqual(self.api.post(report, {"reason": "Hidden"}).status_code, 404)
