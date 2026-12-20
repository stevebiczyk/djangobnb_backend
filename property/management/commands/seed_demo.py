import hashlib
import json
import os
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from allauth.account.models import EmailAddress
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image

from accounts.models import User
from property.models import Amenity, Occupancy, Property, PropertyImage, Reservation

ROOT = Path(__file__).resolve().parents[2] / "demo"


def identity(key):
    return uuid5(NAMESPACE_URL, "django-bnb.demo/v1/" + key)


def load(name):
    data = json.loads((ROOT / (name + ".json")).read_text(encoding="utf-8-sig"))
    if data["version"] != 1:
        raise CommandError("Expected version 1 in " + name)
    return data


def require(valid, message):
    if not valid:
        raise CommandError(message)


def validate(data):
    seen, photos = set(), set()
    require(len(data["hosts"]) == 5 and len(data["guests"]) == 2, "Invalid account count")
    for name in data["hosts"] + data["guests"]:
        require(isinstance(name, str) and 0 < len(name.strip()) <= 255, "Invalid name")
    require(data["homes"], "Empty catalogue")
    for row in data["homes"]:
        fields = {"key", "title", "description", "city", "country", "country_code", "timezone",
                  "host", "currency", "category", "bedrooms", "bathrooms", "price", "guests",
                  "amenities", "photos"}
        require(set(row) == fields, "Missing or unexpected listing fields")
        key = row["key"]
        require(re.fullmatch(r"[0-9]{2,8}", key) and key not in seen, "Invalid or duplicate key")
        seen.add(key)
        require(row["category"] in ("beach", "cabins", "villas", "tiny_homes"), key)
        for field in ("price", "bedrooms", "bathrooms", "guests", "host"):
            require(type(row[field]) is int and row[field] > 0, f"{key} invalid {field}")
        require(row["host"] <= len(data["hosts"]) and row["currency"] == "USD", key)
        for field in ("title", "description", "city", "country", "country_code", "timezone"):
            require(isinstance(row[field], str) and row[field].strip(), f"{key} missing {field}")
        amenities = row["amenities"]
        require(isinstance(amenities, list) and amenities and len(set(amenities)) == len(amenities)
                and all(0 < len(a.strip()) <= 100 for a in amenities), "Invalid amenities")
        require(len(row["photos"]) == 3, f"{key} requires three photos")
        for photo in row["photos"]:
            token = photo["id"]
            require(re.fullmatch(r"[0-9]+-[a-f0-9]+", token) and token not in photos, "Invalid or duplicate photo")
            photos.add(token)
            require(0 < len(photo["alt"].strip()) <= 255, "Invalid alt text")
            path = ROOT / "photos" / (token + ".jpg")
            with Image.open(path) as img:
                require(img.format == "JPEG", "Expected JPEG")
                img.verify()
            require(hashlib.sha256(path.read_bytes()).hexdigest() == photo["sha256"], "Photo mismatch")
    return seen


def account(role, index, name, password):
    key = f"{role}{index}"
    email = f"{key}@demo.example.test"
    uid = identity(key)
    user = User.objects.filter(pk=uid).first()
    if user:
        require(user.email == email and not user.is_staff and not user.is_superuser,
                "Demo identity changed. Aborting.")
        return user
    require(not User.objects.filter(email__iexact=email).exists()
            and not EmailAddress.objects.filter(email__iexact=email).exists(),
            "An account already uses " + email)
    user = User.objects.create_user(id=uid, email=email, name=name, password=password)
    EmailAddress.objects.create(user=user, email=email, primary=True, verified=True)
    return user


def media(photo, dry):
    name = photo["id"] + ".jpg"
    dest = "demo/v1/" + name
    if default_storage.exists(dest):
        with default_storage.open(dest, "rb") as f:
            require(hashlib.sha256(f.read()).hexdigest() == photo["sha256"], "Media collision " + dest)
    elif not dry:
        saved = default_storage.save(dest, ContentFile((ROOT / "photos" / name).read_bytes()))
        require(saved == dest, "Concurrent media write")
    return dest


def upsert(row, hosts, dry):
    values = dict(row)
    key = values.pop("key")
    owner = hosts[values.pop("host") - 1]
    amenities = values.pop("amenities")
    primary, *extras = values.pop("photos")
    home = Property.objects.select_for_update().filter(demo_key=key).first()
    if home:
        require(home.landlord_id == owner.pk, "Listing owner changed for " + key)
    else:
        home = Property(demo_key=key, landlord=owner)
    for field, value in values.items():
        setattr(home, field, value)
    home.image = media(primary, dry)
    home.image_alt = primary["alt"]
    home.image_credit = primary["id"]
    if home._state.adding:
        home.published = True
    home.full_clean()
    home.save()
    home.amenities.set([Amenity.objects.get_or_create(name=a)[0] for a in amenities])
    for position, photo in enumerate(extras, 1):
        PropertyImage.objects.update_or_create(
            property=home, demo_key=f"{key}-{position}",
            defaults=dict(image=media(photo, dry), alt=photo["alt"],
                          credit=photo["id"], position=position))
    return home


def examples(homes, guests, kind):
    for item in load(kind)["items"]:
        home = homes[item["home"]]
        key = kind + "-" + item["key"]
        offset = item["offset"]
        require(type(offset) is int and (offset <= -3 if kind == "past" else 3 <= offset <= 20),
                "Example dates outside allowed range")
        start = home.today() + timedelta(days=offset)
        end = start + timedelta(days=2)
        if kind == "past":
            if Reservation.objects.filter(pk=identity(key)).exists():
                continue
        elif Occupancy.objects.filter(demo_key=key).exists():
            continue
        if home.occupancies.filter(released_at=None, start_date__lt=end, end_date__gt=start).exists():
            continue
        dates = dict(property=home, start_date=start, end_date=end)
        if kind == "past":
            require(item["guest"] in (1, 2), "Unknown guest")
            rate = home.price
            fee = (2 * rate * Decimal("0.10")).quantize(Decimal("0.01"))
            trip = Reservation.objects.create(
                **dates, pk=identity(key), created_by=guests[item["guest"] - 1], guests=1,
                number_of_nights=2, nightly_rate=rate, fee=fee, total_price=2 * rate + fee,
                currency=home.currency, stay_timezone=home.timezone)
            Occupancy.objects.create(**dates, reservation=trip, kind="stay", demo_key=key)
        else:
            Occupancy.objects.create(**dates, kind="block", demo_key=key)


class Command(BaseCommand):
    help = "Import the offline demo catalogue. Set BNB_DEMO_PASSWORD for login on initial creation."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--with-examples", action="store_true")

    def handle(self, *args, **options):
        require(not settings.PRODUCTION, "Demo seed disabled in production")
        dry = options["dry_run"]
        try:
            data = load("catalogue")
            validate(data)
            password = os.getenv("BNB_DEMO_PASSWORD") or None
            with transaction.atomic():
                hosts, guests = ([account(role, i, name, password)
                                  for i, name in enumerate(data[role + "s"], 1)]
                                 for role in ("host", "guest"))
                homes = {row["key"]: upsert(row, hosts, dry) for row in data["homes"]}
                if options["with_examples"]:
                    for kind in ("past", "blocks"):
                        examples(homes, guests, kind)
                if dry:
                    transaction.set_rollback(True)
        except (KeyError, TypeError, ValueError, OSError, ValidationError) as exc:
            raise CommandError(f"Invalid demo data: {exc}") from exc
        prefix = "Dry run" if dry else "Imported"
        self.stdout.write(f"{prefix}: {len(homes)} homes, {len(hosts)} hosts, {len(guests)} guests")

