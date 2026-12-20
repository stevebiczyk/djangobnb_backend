"""Run a repeatable search rehearsal on a dedicated, empty PostgreSQL database."""
import json
from datetime import timedelta
from decimal import Decimal
from statistics import median
from time import perf_counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from property.models import Amenity, Occupancy, Property, Reservation, Review


class Command(BaseCommand):
    help = "Measure anonymous search on synthetic inventory. Only runs on bnb_scale."

    def add_arguments(self, parser):
        parser.add_argument("--size", type=int, default=1000)
        parser.add_argument("--runs", type=int, default=15)

    def handle(self, *args, **opts):
        size, runs = opts["size"], opts["runs"]
        if settings.PRODUCTION or connection.settings_dict["NAME"] != "bnb_scale":
            raise CommandError("Use the isolated bnb_scale database only.")
        if not (10 <= size <= 50000 and 3 <= runs <= 200):
            raise CommandError("Specify 10–50000 homes and 3–200 runs.")
        day = timezone.localdate()
        if not Property.objects.exists() and not User.objects.exists():
            self.populate(size, day)
        if Property.objects.count() != size or Property.objects.exclude(title__startswith="Benchmark ").exists():
            raise CommandError("Use a new empty bnb_scale database for a different size.")
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE")
        api = APIClient()
        cases = {"browse": {}, "destination": {"q": "Newquay"},
                 "filtered": {"q": "Newquay", "guests": 4, "amenities": "Wi-Fi",
                              "start_date": day + timedelta(days=30), "end_date": day + timedelta(days=32)},
                 "price": {"sort": "price", "category": "cabins", "max_price": 130}}
        for label, params in cases.items():
            def fetch():
                result = api.get("/api/properties/", {**params, "page_size": 10}, HTTP_HOST="127.0.0.1")
                if result.status_code != 200 or not result.json()["data"]:
                    raise CommandError(f"Search failed for {label} ({result.status_code})")
                return result.json()["count"]
            with CaptureQueriesContext(connection) as queries:
                count = fetch()
            captured = list(queries)
            timings = []
            for _ in range(runs):
                before = perf_counter()
                fetch()
                timings.append((perf_counter() - before)*1000)
            self.stdout.write(json.dumps(dict(case=label, homes=size, matches=count, runs=runs,
                queries=len(captured), median_ms=round(median(timings), 2),
                p95_ms=round(sorted(timings)[(95*runs-1)//100], 2))))
            with connection.cursor() as cursor:
                for query in captured:
                    if query["sql"].startswith("SELECT"):
                        cursor.execute("EXPLAIN (ANALYZE, BUFFERS) " + query["sql"])
                        self.stdout.write("\n".join(row[0] for row in cursor.fetchall()))

    @transaction.atomic
    def populate(self, size, day):
        host = User.objects.create_user(email="host@scale.example.test")
        guest = User.objects.create_user(email="guest@scale.example.test")
        wifi = Amenity.objects.create(name="Wi-Fi")
        homes = Property.objects.bulk_create([Property(
            title=f"Benchmark {i:06}", city="Newquay" if i % 17 == 0 else f"City {i%43}",
            category=("cabins","beach","villas","tiny_homes")[i%4], country="UK",
            country_code="GB", timezone="Europe/London", price=70+i%200, guests=2+i%7,
            landlord=host, image="benchmark.jpg", bedrooms=2, bathrooms=1)
            for i in range(size)], batch_size=500)
        Property.amenities.through.objects.bulk_create([
            Property.amenities.through(property=h, amenity=wifi) for h in homes], batch_size=500)
        trips = Reservation.objects.bulk_create([Reservation(
            property=h, created_by=guest, guests=1, start_date=day-timedelta(days=5),
            end_date=day-timedelta(days=3), number_of_nights=2, nightly_rate=h.price,
            fee=Decimal(h.price)/5, total_price=Decimal(h.price)*11/5)
            for h in homes], batch_size=500)
        Review.objects.bulk_create([Review(reservation=t, rating=4, body="Demo") for t in trips], batch_size=500)
        Occupancy.objects.bulk_create([Occupancy(
            property=t.property, reservation=t, start_date=t.start_date, end_date=t.end_date, kind="stay")
            for t in trips] + [Occupancy(property=h, kind="block", start_date=day+timedelta(days=30),
            end_date=day+timedelta(days=32)) for h in homes[::3]], batch_size=500)
