from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .models import Conversation
from .token_auth import get_user


class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def member(self, user):
        return user.is_authenticated and await Conversation.objects.filter(
            pk=self.room_id, participants=user).aexists()

    async def connect(self):
        self.room_id = self.scope["url_route"]["kwargs"]["conversation_id"]
        if not await self.member(self.scope["user"]):
            await self.close(code=4403)
            return
        self.group = f"chat_{self.room_id}"
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def history_changed(self, event):
        user = await get_user(self.scope["cookies"]["session_access_token"])
        if not user.is_authenticated:
            await self.close(code=4401)
        elif not await self.member(user):
            await self.close(code=4403)
        else:
            await self.send_json({"type": "history.changed"})

    async def receive_json(self, content, **kwargs):
        # Message submission uses the authenticated, idempotent HTTP endpoint.
        await self.close(code=1008)

    async def disconnect(self, close_code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)
