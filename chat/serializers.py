from rest_framework import serializers

from accounts.serializers import UserDetailSerializer
from .models import Conversation, Message


class ConversationListSerializer(serializers.ModelSerializer):
    participants = UserDetailSerializer(many=True, read_only=True)

    class Meta:
        model = Conversation
        fields = ("id", "participants", "created_at", "modified_at")


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = ("id", "body", "created_by", "created_at")


class ConversationDetailSerializer(ConversationListSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta(ConversationListSerializer.Meta):
        fields = ConversationListSerializer.Meta.fields + ("messages",)
