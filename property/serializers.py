from rest_framework import serializers

from accounts.serializers import UserDetailSerializer
from .models import Property, PropertyImage, Reservation, Review


class PropertiesListSerializer(serializers.ModelSerializer):
    rating = serializers.FloatField(read_only=True)
    review_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Property
        fields = ("id", "title", "price", "currency", "image_url", "image_alt", "city", "country", "category", "published", "rating", "review_count")


class GallerySerializer(serializers.ModelSerializer):
    class Meta:
        model = PropertyImage
        fields = ("id", "url", "alt", "credit", "position")


class PropertiesDetailSerializer(PropertiesListSerializer):
    reviews = serializers.SerializerMethodField()

    def get_reviews(self, obj):
        items = Review.objects.filter(reservation__property=obj, hidden=False).select_related("reservation__created_by")
        return [{"id": item.pk, "rating": item.rating, "body": item.body, "created_at": item.created_at,
                 "author": item.reservation.created_by.name or "Guest"} for item in items]

    landlord = UserDetailSerializer(read_only=True)
    images = GallerySerializer(many=True, read_only=True)
    amenities = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")

    class Meta(PropertiesListSerializer.Meta):
        fields = PropertiesListSerializer.Meta.fields + (
            "description", "bedrooms", "bathrooms", "guests", "landlord",
            "timezone", "country_code", "archived", "image_credit", "today", "images", "amenities", "reviews",
        )


class ReservationsListSerializer(serializers.ModelSerializer):
    reviewed = serializers.SerializerMethodField()

    def get_reviewed(self, obj):
        return hasattr(obj, "review")

    property = PropertiesListSerializer(read_only=True)

    class Meta:
        model = Reservation
        fields = ("id", "start_date", "end_date", "number_of_nights", "guests", "total_price",
                  "property", "nightly_rate", "fee", "currency", "stay_timezone", "status",
                  "cancelled_at", "reviewed")


class ListingUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Property
        fields = ("title", "description", "price", "bedrooms", "bathrooms", "published", "archived",
                  "guests", "country", "country_code", "category", "image", "city", "timezone",
                  "currency", "amenities")
        extra_kwargs = {name: {"min_value": 1} for name in ("guests", "bedrooms", "bathrooms")}

    def validate(self, attrs):
        if attrs.get("archived"):
            attrs["published"] = False
        elif attrs.get("published"):
            attrs["archived"] = False
        if "image" in attrs:
            attrs.update(image_credit="", image_alt="")
        return attrs
