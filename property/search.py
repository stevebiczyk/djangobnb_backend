from django.db.models import Avg, Count, DateField, Exists, F, Func, OuterRef, Q
from django.db.models.functions import Cast, Now
from rest_framework import serializers
from rest_framework.exceptions import NotAuthenticated
from rest_framework.response import Response

from .models import Amenity, Occupancy, Property
from .serializers import PropertiesListSerializer


class Filters(serializers.Serializer):
    q = serializers.CharField(max_length=255, required=False, allow_blank=True)
    category = serializers.ChoiceField(choices=["beach", "villas", "cabins", "tiny_homes"], required=False)
    guests = serializers.IntegerField(min_value=1, max_value=10000, required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    min_price = serializers.DecimalField(12, 2, min_value=0, required=False)
    max_price = serializers.DecimalField(12, 2, min_value=0, required=False)
    amenities = serializers.CharField(required=False, max_length=500)
    sort = serializers.ChoiceField(choices=["title", "price", "-price"], default="title")
    page = serializers.IntegerField(min_value=1, max_value=1000000, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=60, default=24)
    landlord_id = serializers.UUIDField(required=False)
    is_favorites = serializers.BooleanField(default=False)

    def validate(self, attrs):
        start, end = attrs.get("start_date"), attrs.get("end_date")
        if bool(start) != bool(end) or (start and start >= end):
            raise serializers.ValidationError("Choose check-in and a later check-out.")
        if attrs.get("max_price", float("inf")) < attrs.get("min_price", 0):
            raise serializers.ValidationError("Maximum price must be at least the minimum.")
        return attrs


def with_ratings(homes):
    visible = Q(reservations__review__hidden=False)
    return homes.annotate(rating=Avg("reservations__review__rating", filter=visible),
                          review_count=Count("reservations__review", filter=visible))


def results(request):
    form = Filters(data=request.query_params)
    form.is_valid(raise_exception=True)
    params = form.validated_data
    homes = Property.objects.filter(published=True)
    if params["is_favorites"]:
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        homes = homes.filter(favorited=request.user)
    if term := params.get("q"):
        homes = homes.filter(Q(title__icontains=term) | Q(city__icontains=term) |
                             Q(country__icontains=term) | Q(country_code__iexact=term))
    for key, field in (("landlord_id", "landlord_id"), ("category", "category"),
                       ("guests", "guests__gte"), ("min_price", "price__gte"),
                       ("max_price", "price__lte")):
        if key in params:
            homes = homes.filter(**{field: params[key]})
    for name in set(params.get("amenities", "").split(",")):
        if name.strip():
            homes = homes.filter(amenities__name=name.strip())
    if start := params.get("start_date"):
        local = Func(F("timezone"), Now(), function="timezone", output_field=DateField())
        busy = Occupancy.active_between(start, params["end_date"]).filter(property_id=OuterRef("pk"))
        homes = homes.alias(local_day=Cast(local, DateField())).filter(~Exists(busy), local_day__lte=start)
    count = homes.count()
    size, page = params["page_size"], params["page"]
    # Only join reviews for this page, keeping both sorts deterministic.
    order = (params["sort"], "id")
    page_ids = homes.order_by(*order).values("pk")[(page - 1) * size:page * size]
    rows = list(with_ratings(Property.objects.filter(pk__in=page_ids)).order_by(*order))
    favorites = []
    if request.user.is_authenticated:
        favorites = list(request.user.favorites.filter(pk__in=[h.pk for h in rows]).values_list("pk", flat=True))
    amenities = Amenity.objects.filter(property__published=True).order_by("name").values_list("name", flat=True).distinct()
    return Response({"data": PropertiesListSerializer(rows, many=True).data, "favorites": favorites,
                     "count": count, "page": page, "pages": (count + size - 1) // size,
                     "amenities": list(amenities)})

