import tempfile
from collections import Counter
from datetime import timedelta
from io import StringIO
from pathlib import Path
from uuid import uuid4

from django.core.management import call_command, CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from .management.commands.seed_demo import load, validate
from .models import Property, PropertyImage, Occupancy, Reservation


@override_settings(PRODUCTION=False)
class DemoCatalogueTests(APITestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media = Path(media.name)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def seed(self, **options):
        call_command("seed_demo", with_examples=True, stdout=StringIO(), **options)

    def test_dry_run_collision_and_validation(self):
        self.seed(dry_run=True)
        self.assertFalse(User.objects.exists())
        self.assertFalse(Property.objects.exists())
        self.assertFalse(list(self.media.iterdir()))
        data = load("catalogue")
        data["homes"][1]["key"] = data["homes"][0]["key"]
        with self.assertRaises(CommandError):
            validate(data)
        original = User.objects.create_user(email="host2@demo.example.test", name="Existing")
        with self.assertRaises(CommandError):
            self.seed()
        self.assertEqual(User.objects.get().pk, original.pk)
        self.assertFalse(Property.objects.exists())

    def test_repeat_import_and_book_every_home(self):
        self.seed()
        ids = set(Property.objects.values_list("id", flat=True))
        self.seed()
        self.assertEqual(set(Property.objects.values_list("id", flat=True)), ids)
        self.assertEqual(len(ids), 20)
        self.assertEqual(User.objects.count(), 7)
        self.assertEqual(Property.objects.values("landlord").distinct().count(), 5)
        self.assertEqual(Counter(Property.objects.filter(published=True).values_list("category", flat=True)),
                         {"beach": 5, "cabins": 5, "tiny_homes": 5, "villas": 5})
        self.assertEqual(PropertyImage.objects.count(), 40)
        self.assertEqual(len(list(self.media.rglob("*.jpg"))), 60)
        self.assertEqual(Reservation.objects.count(), 2)
        self.assertEqual(Occupancy.objects.filter(kind="block").count(), 4)
        guest = User.objects.create_user(email="other@example.test")
        self.client.force_authenticate(guest)
        start = timezone.localdate() + timedelta(days=30)
        stay = dict(start_date=str(start), end_date=str(start + timedelta(days=2)), guests=2)
        for home in Property.objects.all():
            with self.subTest(key=home.demo_key):
                url = f"/api/properties/{home.pk}/"
                detail = self.client.get(url).json()
                self.assertEqual(len(detail["images"]), 2)
                self.assertTrue(detail["image_alt"] and detail["amenities"])
                quote = self.client.post(url + "quote/", stay).json()
                if home.demo_key == "01":
                    self.assertEqual(quote["total_price"], "264.00")
                result = self.client.post(url + "booking/", dict(
                    **stay, quote=quote["quote"], request_id=str(uuid4())), format="json")
                self.assertEqual(result.status_code, 201)
        snapshot = list(guest.reservations.order_by("id").values())
        self.assertEqual(len(snapshot), 20)
        self.seed()
        self.assertEqual(list(guest.reservations.order_by("id").values()), snapshot)
        self.assertEqual(Occupancy.objects.filter(released_at=None).count(), 26)

