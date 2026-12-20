from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from django.db import transaction
from .search import results, with_ratings
from .forms import PropertyForm
from .models import Property
from .serializers import (ListingUpdateSerializer, PropertiesListSerializer,
                          PropertiesDetailSerializer, ReservationsListSerializer)


@api_view(["GET"])
@permission_classes([AllowAny])
def properties_list(request):
    return results(request)


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticatedOrReadOnly])
@transaction.atomic
def properties_detail(request, pk):
    homes = Property.objects.select_for_update() if request.method == "PATCH" else with_ratings(Property.objects.all())
    home = get_object_or_404(homes, pk=pk)
    if request.method == "PATCH":
        if home.landlord_id != request.user.pk:
            raise PermissionDenied()
        serializer = ListingUpdateSerializer(home, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    if not home.published and home.landlord_id != request.user.pk:
        from rest_framework.exceptions import NotFound
        raise NotFound()
    return Response(PropertiesDetailSerializer(home).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def property_reservations(request, pk):
    home = get_object_or_404(Property, pk=pk)
    if not home.published and home.landlord_id != request.user.pk:
        from rest_framework.exceptions import NotFound
        raise NotFound()
    return Response(list(home.occupancies.filter(released_at=None)
                         .order_by("start_date").values("start_date", "end_date")))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_reservations(request):
    trips = request.user.reservations.select_related("property", "review").order_by("-created_at")
    return Response(ReservationsListSerializer(trips, many=True).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_property(request):
    form = PropertyForm(request.data, request.FILES)
    if not form.is_valid():
        return Response({"errors": form.errors}, status=400)
    home = form.save(commit=False)
    home.published = request.data.get("draft") != "true"
    home.landlord = request.user
    home.save()
    return Response({"success": True, "id": home.pk})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_favorite(request, pk):
    home = get_object_or_404(Property, pk=pk, published=True)
    saved = home.favorited.filter(pk=request.user.pk).exists()
    if saved:
        home.favorited.remove(request.user)
    else:
        home.favorited.add(request.user)
    return Response({"id": str(home.pk), "is_favorite": not saved})
