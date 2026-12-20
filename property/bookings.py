from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import Occupancy, Property, Reservation
from .serializers import ReservationsListSerializer


class Conflict(APIException):
    status_code = 409
    default_detail = "Those nights are unavailable. Choose different dates."


class Dates(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, data):
        if data["start_date"] >= data["end_date"]:
            raise ValidationError("Check-out must be after check-in.")
        return data


class Stay(Dates):
    guests = serializers.IntegerField(min_value=1)


class Confirmation(Stay):
    request_id = serializers.UUIDField()
    quote = serializers.CharField(max_length=2048)


def read(schema, request):
    form = schema(data=request.data)
    form.is_valid(raise_exception=True)
    return form.validated_data


def check_dates(home, start_date, end_date):
    if start_date < home.today():
        raise ValidationError("Check-in cannot be in the past.")
    if Occupancy.active_between(start_date, end_date).filter(property=home).exists():
        raise Conflict()


def price(home, user, start_date, end_date, guests):
    if not home.published:
        raise Conflict("This home is no longer available.")
    if home.landlord_id == user.pk:
        raise PermissionDenied("Hosts cannot reserve their own property.")
    if guests > home.guests:
        raise ValidationError(f"This property sleeps up to {home.guests}.")
    if home.price <= 0:
        raise ValidationError("A valid nightly rate is required.")
    check_dates(home, start_date, end_date)
    nights = (end_date - start_date).days
    subtotal = home.price * nights
    fee = (subtotal * Decimal("0.10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return dict(number_of_nights=nights, nightly_rate=home.price, fee=fee,
                total_price=subtotal + fee, currency=home.currency, stay_timezone=home.timezone)


def terms(home, stay, amounts):
    return {"property": str(home.pk), **{k: str(v) for k, v in {**stay, **amounts}.items()}}


@api_view(["POST"])
@permission_classes([AllowAny])
def quote(request, pk):
    home = get_object_or_404(Property, pk=pk, published=True)
    stay = read(Stay, request)
    amounts = price(home, request.user, **stay)
    details = terms(home, stay, amounts)
    token = signing.dumps(details, salt="bnb.quote")
    return Response({**details, "number_of_nights": amounts["number_of_nights"],
                     "guests": stay["guests"], "quote": token})


def notify(trip, event):
    subject = f"Django BnB demo booking {event}"
    message = (
        f"{trip.property.title}\n{trip.start_date} to {trip.end_date} "
        f"({trip.number_of_nights} nights, {trip.guests} guests)\n"
        f"{trip.currency} {trip.total_price} including fees\nReference {trip.pk}\n"
        "No payment has been taken."
    )
    for address in (trip.created_by.email, trip.property.landlord.email):
        transaction.on_commit(
            lambda email=address: send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [email]),
            robust=True,
        )


def result(trip, status=200):
    return Response({"success": True, "reservation": ReservationsListSerializer(trip).data},
                    status=status)


def handle_constraint(error):
    diag = getattr(error.__cause__, "diag", None)
    if getattr(diag, "constraint_name", None) in {
        "no_active_occupancy_overlap", "unique_guest_request",
    }:
        raise Conflict() from error
    raise error


@api_view(["POST"])
def book_property(request, pk):
    stay = read(Confirmation, request)
    key = stay.pop("request_id")
    token = stay.pop("quote")
    try:
        with transaction.atomic():
            home = get_object_or_404(Property.objects.select_for_update(), pk=pk)
            previous = request.user.reservations.filter(request_id=key).first()
            if previous:
                if previous.property_id != pk or any(
                    getattr(previous, field) != value for field, value in stay.items()
                ):
                    raise Conflict("That request was already used for a different stay.")
                return result(previous)
            amounts = price(home, request.user, **stay)
            try:
                approved = signing.loads(token, salt="bnb.quote", max_age=900)
            except signing.BadSignature:
                approved = None
            if approved != terms(home, stay, amounts):
                raise Conflict("Your quote changed or expired. Review the new total and confirm again.")
            trip = Reservation.objects.create(property=home, created_by=request.user,
                                              request_id=key, **stay, **amounts)
            Occupancy.objects.create(property=home, reservation=trip, kind="stay",
                                     start_date=trip.start_date, end_date=trip.end_date)
            notify(trip, "confirmed")
            return result(trip, 201)
    except IntegrityError as error:
        handle_constraint(error)


@api_view(["POST"])
@transaction.atomic
def cancel(request, pk):
    trip = get_object_or_404(request.user.reservations.select_for_update(), pk=pk)
    if trip.cancelled_at:
        return result(trip)
    if trip.status() != "upcoming":
        raise Conflict("Only upcoming stays can be cancelled before check-in day.")
    trip.cancelled_at = timezone.now()
    trip.save(update_fields=["cancelled_at"])
    Occupancy.objects.filter(reservation=trip).update(released_at=trip.cancelled_at)
    notify(trip, "cancelled")
    return result(trip)


@api_view(["GET", "POST"])
def host_blocks(request, pk):
    home = get_object_or_404(request.user.properties, pk=pk)
    if request.method == "GET":
        return Response(list(home.occupancies.filter(kind="block", released_at=None)
                             .order_by("start_date").values("id", "start_date", "end_date")))
    dates = read(Dates, request)
    try:
        with transaction.atomic():
            home = request.user.properties.select_for_update().get(pk=pk)
            check_dates(home, **dates)
            slot = Occupancy.objects.create(property=home, kind="block", **dates)
            return Response({"id": slot.pk, **dates}, status=201)
    except IntegrityError as error:
        handle_constraint(error)


@api_view(["POST"])
def release_block(request, pk, block_id):
    home = get_object_or_404(request.user.properties, pk=pk)
    slot = get_object_or_404(home.occupancies, kind="block", pk=block_id)
    if not slot.released_at:
        slot.released_at = timezone.now()
        slot.save(update_fields=["released_at"])
    return Response({"success": True})
