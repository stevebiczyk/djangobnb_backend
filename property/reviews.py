from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .models import Review, ReviewReport


class ReviewInput(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    body = serializers.CharField(max_length=2000)


class ReportInput(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


@api_view(["POST"])
@transaction.atomic
def review(request, pk):
    trip = get_object_or_404(request.user.reservations.select_for_update(), pk=pk)
    if trip.status() != "past" or trip.property.landlord_id == request.user.pk:
        raise ValidationError("You can only review a completed stay as its guest.")
    form = ReviewInput(data=request.data)
    form.is_valid(raise_exception=True)
    item, created = Review.objects.get_or_create(reservation=trip, defaults=form.validated_data)
    if not created:
        return Response({"detail": "This stay already has a review."}, status=409)
    return Response({"id": item.pk}, status=201)


@api_view(["POST"])
def report(request, pk):
    item = get_object_or_404(Review, pk=pk, hidden=False, reservation__property__published=True)
    if item.reservation.created_by_id == request.user.pk:
        raise ValidationError("You cannot report your own review.")
    form = ReportInput(data=request.data)
    form.is_valid(raise_exception=True)
    _, created = ReviewReport.objects.get_or_create(review=item, reporter=request.user,
                                                     defaults=form.validated_data)
    return Response({"success": True}, status=201 if created else 200)
