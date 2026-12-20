from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import User
from .models import Conversation, Message
from .serializers import ConversationListSerializer, ConversationDetailSerializer, MessageSerializer


@api_view(["GET"])
def conversations_list(request):
    rooms = request.user.conversations.prefetch_related("participants").order_by("-modified_at", "id")
    return Response(ConversationListSerializer(rooms, many=True).data)


@api_view(["POST"])
@transaction.atomic
def contact(request, pk):
    if pk == request.user.pk:
        raise ValidationError("You cannot contact yourself.")
    # Lock in a consistent order so concurrent clicks reuse the same pair.
    people = list(User.objects.select_for_update().filter(
        pk__in=[pk, request.user.pk], is_active=True).order_by("pk"))
    if len(people) != 2 or not any(
        person.pk == pk and person.properties.filter(published=True).exists() for person in people
    ):
        raise PermissionDenied("This host is unavailable.")
    room = Conversation.objects.annotate(size=Count("participants")).filter(
        size=2, participants=request.user).filter(participants=pk).order_by("-modified_at").first()
    if not room:
        room = Conversation.objects.create()
        room.participants.add(*people)
    return Response(ConversationListSerializer(room).data)


class Draft(serializers.Serializer):
    body = serializers.CharField(max_length=2000)
    request_id = serializers.UUIDField()


@api_view(["GET", "POST"])
def conversations_detail(request, pk):
    if request.method == "GET":
        room = get_object_or_404(request.user.conversations.prefetch_related("participants"), pk=pk)
        return Response(ConversationDetailSerializer(room).data)
    with transaction.atomic():
        room = get_object_or_404(request.user.conversations.select_for_update(), pk=pk)
        draft = Draft(data=request.data)
        draft.is_valid(raise_exception=True)
        recipients = list(room.participants.exclude(pk=request.user.pk).filter(is_active=True))
        if len(recipients) != 1 or room.participants.count() != 2:
            raise ValidationError("This conversation is read-only.")
        message, created = Message.objects.get_or_create(
            conversation=room, created_by=request.user, request_id=draft.validated_data["request_id"],
            defaults={"recipient": recipients[0], "body": draft.validated_data["body"]})
        if message.body != draft.validated_data["body"]:
            raise ValidationError("This request has already been sent.")
        if created:
            room.modified_at = timezone.now()
            room.save(update_fields=["modified_at"])
            # Only signal the change after commit. History always goes through the scoped API.
            transaction.on_commit(lambda: async_to_sync(get_channel_layer().group_send)(
                f"chat_{pk}", {"type": "history.changed"}), robust=True)
    return Response(MessageSerializer(message).data, status=201 if created else 200)
