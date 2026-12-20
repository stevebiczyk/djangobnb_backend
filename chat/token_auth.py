from channels.sessions import CookieMiddleware

from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth.models import AnonymousUser
from rest_framework.exceptions import AuthenticationFailed
from accounts.tokens import SessionJWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError


@database_sync_to_async
def get_user(raw):
    auth = SessionJWTAuthentication()
    try:
        return auth.get_user(auth.get_validated_token(raw))
    except (AuthenticationFailed, TokenError, ValueError, KeyError):
        return AnonymousUser()


class AccessMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        token = scope["cookies"].get("session_access_token")
        user = await get_user(token) if token else AnonymousUser()
        return await super().__call__({**scope, "user": user}, receive, send)


def TokenAuthMiddleware(inner):
    return CookieMiddleware(AccessMiddleware(inner))
