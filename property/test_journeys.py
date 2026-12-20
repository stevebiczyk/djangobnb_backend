from uuid import uuid4

from rest_framework.test import APITestCase

from accounts.models import User
from .models import Amenity, Occupancy, Property, Reservation
from .test_baseline import create_home, dates


class Journeys(APITestCase):
    def setUp(self):
        self.home = create_home()
        self.home.city = "Newquay"
        self.home.guests = 4
        self.home.save()
        self.home.amenities.add(Amenity.objects.create(name="Deck"))
        self.guest = User.objects.create_user(email="traveller@example.test")
        self.client.force_authenticate(self.guest)
        self.root = "/api/properties/"
        self.url = self.root + str(self.home.id) + "/"
        self.stay = dict(dates(), guests=4)

    def search(self, **kw):
        response = self.client.get(self.root, {**self.stay, **kw})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["count"]

    def test_filters_blocks_and_paging(self):
        self.assertEqual(self.search(q="newQUAY", amenities="Deck", category="cabins",
                                     min_price=120, max_price=120), 1)
        for args in (dict(q="Italy"), dict(guests=5), dict(amenities="Deck,Pool"),
                     dict(min_price=121), dict(max_price=119), dict(category="beach")):
            self.assertEqual(self.search(**args), 0)
        self.assertEqual(self.client.get(self.root, {"start_date": "2027-01-02"}).status_code, 400)
        self.assertEqual(self.client.get(self.root, {"page": 0}).status_code, 400)
        self.assertEqual(self.search(**dates(-5)), 0)
        Occupancy.objects.create(property=self.home, kind="block", start_date=self.stay["start_date"],
                                 end_date=self.stay["end_date"])
        self.assertEqual(self.search(), 0)
        self.assertEqual(self.search(**dates(12)), 1)
        for i in range(3):
            Property.objects.create(title="Same", guests=4, price=125, landlord=self.home.landlord,
                                    bedrooms=1, bathrooms=1, image="test.jpg")
        pages = [self.client.get(self.root, dict(page=p, page_size=2, sort="price")).json()
                 for p in (1, 2)]
        self.assertEqual(len({h["id"] for page in pages for h in page["data"]}), 4)

    def test_visibility_archive_and_owner_boundaries(self):
        quote = self.client.post(self.url + "quote/", self.stay).json()
        trip = self.client.post(self.url + "booking/", dict(**self.stay, quote=quote["quote"],
                                request_id=uuid4()), format="json").json()["reservation"]
        self.assertEqual(self.search(), 0)
        dashboard = self.root + "hosting/"
        self.assertEqual(self.client.get(dashboard).json()["trips"], [])
        self.assertEqual(self.client.post(self.url + "photos/", {"order": [0]}, format="json").status_code, 404)
        self.assertEqual(self.client.patch(self.url, {"archived": True}, format="json").status_code, 403)
        self.client.force_authenticate(self.home.landlord)
        photo = self.home.images.create(image="other.jpg", alt="Other", position=1)
        self.assertEqual(self.client.post(self.url + "photos/", {"order": [photo.pk, 0]},
                                          format="json").status_code, 200)
        self.home.refresh_from_db()
        self.assertEqual(self.home.image.name, "other.jpg")
        self.assertEqual(self.client.patch(self.url, {"archived": True}, format="json").status_code, 200)
        self.assertEqual(self.client.get(dashboard).json()["trips"][0]["id"], trip["id"])
        self.assertEqual(self.client.get(self.root).json()["count"], 0)
        self.client.force_authenticate(self.guest)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(Reservation.objects.count(), 1)
        self.assertEqual(self.client.post(self.root + "reservations/" + trip["id"] + "/cancel/").status_code, 200)
        self.client.force_authenticate(self.home.landlord)
        self.assertEqual(self.client.get(dashboard).json()["trips"], [])
        self.client.patch(self.url, {"published": True}, format="json")
        self.assertEqual(self.search(), 1)
