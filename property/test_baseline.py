from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from django.core import mail
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from .models import Occupancy, Property, Reservation


def create_home():
    host = User.objects.create_user(email="host@example.test")
    return Property.objects.create(
        landlord=host, title="Baseline Cottage", price=120, bedrooms=1,
        bathrooms=1, guests=2, category="cabins", country="UK",
        country_code="GB", image="baseline.jpg",
    )


def dates(offset=10):
    start = timezone.localdate() + timedelta(days=offset)
    return dict(start_date=start.isoformat(), end_date=(start + timedelta(days=2)).isoformat(),
                guests=1)


class BookingBaseline(APITestCase):
    def setUp(self):
        self.guest = User.objects.create_user(email="guest@example.test")
        self.home = create_home()
        self.host = self.home.landlord
        self.url = f"/api/properties/{self.home.pk}/"
        self.stay = dates()

    def authenticate(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def payload(self, stay=None):
        self.authenticate(self.guest)
        stay = stay or self.stay
        quoted = self.client.post(self.url + "quote/", stay).json()
        return dict(**stay, quote=quoted["quote"], request_id=str(uuid4()))

    def confirm(self, data):
        return self.client.post(self.url + "booking/", data, format="json")

    def test_public_listing(self):
        response = self.client.get("/api/properties/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"][0]["id"], str(self.home.pk))

    def test_anonymous_writes_are_denied(self):
        for url in (self.url + "booking/", self.url + "toggle_favorite/", "/api/properties/create/"):
            with self.subTest(url=url):
                self.assertIn(self.client.post(url, self.stay).status_code, (401, 403))
        self.assertFalse(Reservation.objects.exists())

    def test_booking_and_private_trip_list(self):
        self.assertEqual(self.confirm(self.payload()).status_code, 201)
        trip = Reservation.objects.get()
        public = self.client.get(self.url + "reservations/").json()[0]
        self.assertEqual(set(public), {"start_date", "end_date"})
        self.assertEqual(trip.created_by, self.guest)
        self.assertEqual(trip.property, self.home)
        url = "/api/properties/reservations/mine/"
        self.assertEqual(self.client.get(url).json()[0]["id"], str(trip.pk))
        self.authenticate(self.host)
        self.assertEqual(self.client.get(url).json(), [])

    def test_favourite_survives_refresh(self):
        self.authenticate(self.guest)
        result = self.client.post(self.url + "toggle_favorite/")
        self.assertTrue(result.json()["is_favorite"])
        data = self.client.get("/api/properties/?is_favorites=true").json()
        self.assertIn(str(self.home.pk), data["favorites"])

    def test_overlap_retry_and_adjacent(self):
        payload = self.payload()
        first = self.confirm(payload)
        self.assertEqual(first.status_code, 201)
        replay = self.confirm(payload)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(first.json(), replay.json())
        self.assertEqual(self.confirm(dict(payload, guests=2)).status_code, 409)
        self.assertEqual(self.confirm(dict(payload, request_id=str(uuid4()))).status_code, 409)
        self.assertEqual(Reservation.objects.count(), 1)
        self.assertEqual(self.confirm(self.payload(dates(12))).status_code, 201)

    def test_server_owns_total_and_snapshot(self):
        data = self.payload()
        response = self.confirm(dict(data, number_of_nights=9, total_price="1", fee=0))
        self.assertEqual(response.status_code, 201)
        self.home.price = 200
        self.home.save()
        trip = Reservation.objects.get()
        self.assertEqual((trip.number_of_nights, trip.nightly_rate, trip.fee, trip.total_price),
                         (2, Decimal("120.00"), Decimal("24.00"), Decimal("264.00")))

    def test_quote_changes_and_rounding(self):
        data = self.payload()
        self.home.price = Decimal("122.03")
        self.home.save()
        self.assertEqual(self.confirm(data).status_code, 409)
        self.assertFalse(Reservation.objects.exists())
        self.assertEqual(self.confirm(self.payload()).json()["reservation"]["total_price"], "268.47")

    def test_validation(self):
        data = self.payload()
        for change in (dates(-2), {"end_date": data["start_date"]}, {"guests": 0}, {"guests": 3}):
            self.assertEqual(self.confirm({**data, **change}).status_code, 400)
        self.authenticate(self.host)
        self.assertEqual(self.confirm(data).status_code, 403)
        self.authenticate(self.guest)
        self.home.published = False
        self.home.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.confirm(data).status_code, 409)
        self.assertFalse(Reservation.objects.exists())

    def test_cancel_release_history_and_email(self):
        data = self.payload()
        with self.captureOnCommitCallbacks(execute=True):
            trip = self.confirm(data).json()["reservation"]
        self.assertEqual({m.to[0] for m in mail.outbox}, {self.host.email, self.guest.email})
        path = f"/api/properties/reservations/{trip['id']}/cancel/"
        self.authenticate(self.host)
        self.assertEqual(self.client.post(path).status_code, 404)
        self.authenticate(self.guest)
        with self.captureOnCommitCallbacks(execute=True):
            cancelled = self.client.post(path).json()["reservation"]
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual(self.client.get(self.url + "reservations/").json(), [])
        self.assertEqual(self.confirm(data).json()["reservation"]["status"], "cancelled")
        self.assertEqual(self.confirm(self.payload()).status_code, 201)
        self.assertEqual(Reservation.objects.count(), 2)

    def test_checkin_day_cannot_be_cancelled(self):
        trip = self.confirm(self.payload(dates(0))).json()["reservation"]
        path = f"/api/properties/reservations/{trip['id']}/cancel/"
        self.assertEqual(self.client.post(path).status_code, 409)

    def test_blocks_and_database_constraint(self):
        payload = self.payload()
        url = self.url + "blocks/"
        self.assertEqual(self.client.post(url, self.stay).status_code, 404)
        self.authenticate(self.host)
        block = self.client.post(url, self.stay).json()["id"]
        with self.assertRaises(IntegrityError), transaction.atomic():
            Occupancy.objects.create(property=self.home, kind="block",
                                     start_date=dates(11)["start_date"], end_date=dates(11)["end_date"])
        self.authenticate(self.guest)
        self.assertEqual(self.confirm(payload).status_code, 409)
        self.authenticate(self.host)
        self.assertEqual(self.client.post(f"{url}{block}/release/").status_code, 200)
        self.authenticate(self.guest)
        self.assertEqual(self.confirm(payload).status_code, 201)


class ConcurrentBookings(TransactionTestCase):
    def test_one_winner(self):
        home = create_home()
        url = f"/api/properties/{home.pk}/"
        stay = dates()
        quote = APIClient().post(url + "quote/", stay).json()["quote"]
        guests = [User.objects.create_user(email=f"guest{i}@example.test") for i in range(2)]
        barrier = Barrier(2, timeout=15)

        def submit(user):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait()
                return client.post(url + "booking/", dict(**stay, quote=quote, request_id=uuid4())).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(submit, guests)), [201, 409])
        self.assertEqual(Reservation.objects.count(), 1)
        self.assertEqual(Occupancy.objects.count(), 1)
