from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Amenity, PropertyImage, Reservation
from .serializers import PropertiesDetailSerializer, ReservationsListSerializer


@api_view(["GET"])
def dashboard(request):
    homes = request.user.properties.prefetch_related("amenities", "images").select_related("landlord")
    trips = Reservation.objects.filter(property__landlord=request.user, cancelled_at=None,
                                       review_reason="").select_related("property", "created_by", "review")
    upcoming = []
    for trip in trips.order_by("start_date", "id"):
        if trip.status() in ("upcoming", "current"):
            upcoming.append({**ReservationsListSerializer(trip).data, "guest": trip.created_by.name})
    return Response({"homes": PropertiesDetailSerializer(homes.order_by("title", "id"), many=True).data,
                     "trips": upcoming, "amenities": list(Amenity.objects.order_by("name").values("id", "name"))})


class Upload(serializers.Serializer):
    image = serializers.ImageField()
    alt = serializers.CharField(max_length=255)


class Order(serializers.Serializer):
    order = serializers.ListField(child=serializers.IntegerField(min_value=0), allow_empty=False)


@api_view(["POST"])
@transaction.atomic
def photos(request, pk):
    home = get_object_or_404(request.user.properties.select_for_update(), pk=pk)
    gallery = list(home.images.all())
    if "image" in request.FILES:
        form = Upload(data=request.data)
        form.is_valid(raise_exception=True)
        PropertyImage.objects.create(property=home, position=len(gallery) + 1, **form.validated_data)
    else:
        form = Order(data=request.data)
        form.is_valid(raise_exception=True)
        order = form.validated_data["order"]
        # Zero represents the cover. Move the file, description and credit together.
        slots = {0: (home.image.name, home.image_alt, home.image_credit)}
        slots.update({g.pk: (g.image.name, g.alt, g.credit) for g in gallery})
        if sorted(order) != sorted(slots):
            raise serializers.ValidationError("Photos changed. Reload and select the order again.")
        home.image, home.image_alt, home.image_credit = slots[order[0]]
        home.save(update_fields=["image", "image_alt", "image_credit"])
        for index, photo in enumerate(gallery, 1):
            photo.position = index
            photo.image, photo.alt, photo.credit = slots[order[index]]
            photo.save()
    return Response(PropertiesDetailSerializer(home).data)

