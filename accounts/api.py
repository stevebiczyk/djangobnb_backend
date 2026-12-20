from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import User
from .serializers import UserDetailSerializer


@api_view(["GET"])
@permission_classes([AllowAny])
def landlord_details(request, pk):
    host = get_object_or_404(User.objects.distinct(), pk=pk, is_active=True, properties__published=True)
    return Response(UserDetailSerializer(host).data)
