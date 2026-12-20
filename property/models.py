import uuid
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db.models.functions import Upper
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from accounts.models import User


def validate_timezone(value):
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationError("Use an IANA timezone such as Europe/London.") from exc


class Amenity(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Property(models.Model):
    demo_key = models.CharField(max_length=40, unique=True, null=True, editable=False)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField()
    price = models.DecimalField(db_column="price_per_night", max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, default="USD",
                                choices=[("USD", "USD"), ("GBP", "GBP"), ("EUR", "EUR")])
    city = models.CharField(max_length=120, blank=True)
    timezone = models.CharField(max_length=64, default="UTC", validators=[validate_timezone])
    published = models.BooleanField(default=True)
    archived = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=~models.Q(published=True, archived=True),
                                              name="no_archived_public_home")]
        indexes = [
            models.Index(fields=["published", "category", "price", "id"], name="listing_category_price"),
            models.Index(fields=["published", "title", "id"], name="listing_title"),
            *[GinIndex(OpClass(Upper(field), name="gin_trgm_ops"), name=f"listing_{field}_text")
              for field in ("city", "country", "title")],
        ]
    amenities = models.ManyToManyField(Amenity, blank=True)
    bedrooms = models.IntegerField()
    bathrooms = models.IntegerField()
    guests = models.IntegerField(validators=[MinValueValidator(1)])
    country = models.CharField(max_length=255)
    country_code = models.CharField(max_length=10)
    category = models.CharField(max_length=255)
    favorited = models.ManyToManyField(User, related_name="favorites", blank=True)
    image = models.ImageField(upload_to="uploads/properties")
    image_alt = models.CharField(max_length=255, blank=True)
    image_credit = models.CharField(max_length=255, blank=True)
    landlord = models.ForeignKey(User, related_name="properties", on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    def image_url(self):
        return f"{settings.WEBSITE_URL}{self.image.url}"

    def today(self):
        return timezone.localdate(timezone=ZoneInfo(self.timezone))


class PropertyImage(models.Model):
    demo_key = models.CharField(max_length=40, unique=True, null=True, editable=False)
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="uploads/properties")
    credit = models.CharField(max_length=255, blank=True)
    alt = models.CharField(max_length=255)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("position", "pk")

    def url(self):
        return f"{settings.WEBSITE_URL}{self.image.url}"


class Reservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    property = models.ForeignKey(Property, related_name="reservations", on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()
    number_of_nights = models.IntegerField()
    guests = models.IntegerField()
    legacy_total = models.FloatField(null=True, editable=False)
    nightly_rate = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    fee = models.DecimalField(max_digits=20, decimal_places=2, null=True)
    total_price = models.DecimalField(max_digits=20, decimal_places=2, null=True)
    currency = models.CharField(max_length=3, default="USD")
    stay_timezone = models.CharField(max_length=64, default="UTC")
    request_id = models.UUIDField(null=True, editable=False)
    review_reason = models.CharField(max_length=255, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="reservations", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    def status(self):
        if self.review_reason:
            return "review"
        if self.cancelled_at:
            return "cancelled"
        today = timezone.localdate(timezone=ZoneInfo(self.stay_timezone))
        if self.end_date <= today:
            return "past"
        return "current" if self.start_date <= today else "upcoming"

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["created_by", "request_id"], name="unique_guest_request"),
            models.CheckConstraint(
                condition=~models.Q(review_reason="") | (
                    models.Q(end_date__gt=models.F("start_date"), number_of_nights__gt=0, guests__gt=0)
                    & models.Q(nightly_rate__isnull=False, nightly_rate__gt=0, fee__isnull=False,
                               fee__gte=0, total_price__isnull=False, total_price__gt=0)
                    & models.Q(total_price=models.F("nightly_rate") * models.F("number_of_nights")
                               + models.F("fee"))
                ),
                name="reservation_valid_or_review",
            ),
        ]


class Occupancy(models.Model):
    @classmethod
    def active_between(cls, start, end):
        return cls.objects.filter(released_at=None, start_date__lt=end, end_date__gt=start)

    demo_key = models.CharField(max_length=40, unique=True, null=True, editable=False)
    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="occupancies")
    reservation = models.OneToOneField(Reservation, on_delete=models.PROTECT, null=True,
                                        related_name="occupancy")
    kind = models.CharField(max_length=12, choices=[
        ("stay", "Stay"), ("block", "Host block"), ("review", "Legacy review")])
    start_date = models.DateField()
    end_date = models.DateField()
    released_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(end_date__gt=models.F("start_date")),
                                   name="occupancy_positive_length"),
            models.CheckConstraint(condition=(
                models.Q(kind="stay", reservation__isnull=False)
                | models.Q(kind__in=["block", "review"], reservation__isnull=True)
            ), name="occupancy_correct_source"),
            ExclusionConstraint(
                name="no_active_occupancy_overlap",
                expressions=[
                    ("property", RangeOperators.EQUAL),
                    (models.Func("start_date", "end_date", function="DATERANGE",
                                 output_field=DateRangeField()), RangeOperators.OVERLAPS),
                ],
                condition=models.Q(released_at__isnull=True),
            ),
        ]


class Review(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reservation = models.OneToOneField(Reservation, related_name="review", on_delete=models.PROTECT)
    rating = models.PositiveSmallIntegerField()
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    hidden = models.BooleanField(default=False)

    class Meta:
        ordering = ("-created_at", "id")
        constraints = [models.CheckConstraint(condition=models.Q(rating__range=(1, 5)),
                                              name="review_rating_range")]

    def __str__(self):
        return f"{self.reservation.property.title} · {self.rating}/5"


class ReviewReport(models.Model):
    review = models.ForeignKey(Review, related_name="reports", on_delete=models.CASCADE)
    reporter = models.ForeignKey(User, on_delete=models.CASCADE)
    reason = models.TextField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("review", "reporter"), name="one_report_per_user")]

    def __str__(self):
        return f"Report for {self.review}"
