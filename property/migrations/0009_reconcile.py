from decimal import Decimal, ROUND_HALF_UP

from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations


def reconcile(apps, schema_editor):
    db = schema_editor.connection.alias
    Home = apps.get_model("property", "Property")
    Trip = apps.get_model("property", "Reservation")
    for home in Home.objects.using(db).iterator():
        if home.price <= 0 or home.guests < 1:
            home.published = False
        # Track the furthest checkout so nested overlaps flag every affected stay.
        last = None
        for trip in Trip.objects.using(db).filter(property=home).order_by("start_date", "end_date"):
            trip.currency = home.currency
            trip.stay_timezone = home.timezone
            days = (trip.end_date - trip.start_date).days
            total = Decimal(str(trip.legacy_total))
            issues = []
            if days <= 0:
                issues.append("invalid dates")
                home.published = False
            elif last and last.end_date > trip.start_date:
                issues.append("overlap")
                if "overlap" not in last.review_reason:
                    last.review_reason = (last.review_reason + " overlap").strip()
                    last.save(using=db, update_fields=["review_reason"])
            if days > 0 and (last is None or trip.end_date > last.end_date):
                last = trip
            if not 1 <= trip.guests <= home.guests:
                issues.append("capacity")
            if trip.number_of_nights != days:
                issues.append("night count")
            if trip.created_by_id == home.landlord_id:
                issues.append("self booking")
            subtotal = home.price * days
            fee = (subtotal * Decimal("0.10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if (not total.is_finite() or total <= 0 or home.price <= 0 or days <= 0
                    or abs(total - (subtotal + fee)) >= Decimal("0.005")):
                issues.append("unverified amount")
            else:
                trip.nightly_rate = home.price
                trip.total_price = subtotal + fee
                trip.fee = fee
            trip.review_reason = ", ".join(issues)
            trip.save(using=db)
        if not home.published:
            home.save(using=db, update_fields=["published"])


def occupy(apps, schema_editor):
    db = schema_editor.connection.alias
    Trip = apps.get_model("property", "Reservation")
    Occupancy = apps.get_model("property", "Occupancy")
    slots = Occupancy.objects.using(db)
    pending = None
    for trip in Trip.objects.using(db).order_by("property_id", "start_date", "end_date").iterator():
        if trip.end_date <= trip.start_date:
            continue
        if not trip.review_reason:
            slots.create(property_id=trip.property_id, reservation=trip, kind="stay",
                         start_date=trip.start_date, end_date=trip.end_date)
        elif pending and pending.property_id == trip.property_id and pending.end_date > trip.start_date:
            pending.end_date = max(pending.end_date, trip.end_date)
            pending.save(using=db, update_fields=["end_date"])
        else:
            pending = slots.create(property_id=trip.property_id, kind="review",
                                   start_date=trip.start_date, end_date=trip.end_date)


class Migration(migrations.Migration):
    dependencies = [("property", "0008_listing_and_price_fields")]
    operations = [
        BtreeGistExtension(),
        migrations.RunPython(reconcile),
        migrations.RunPython(occupy),
    ]
