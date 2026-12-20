"""Tie browser access to the current outstanding refresh token."""
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken


class SessionRefresh(RefreshToken):
    @property
    def access_token(self):
        token = super().access_token
        token["session_jti"] = self["jti"]
        return token


class SessionClaims(TokenObtainPairSerializer):
    token_class = SessionRefresh


class RotateSession(TokenRefreshSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        # SimpleJWT normally issues access before rotating the refresh identifier.
        data["access"] = str(SessionRefresh(data["refresh"]).access_token)
        return data


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        session = validated_token.get("session_jti")
        if session and BlacklistedToken.objects.filter(token__jti=session).exists():
            raise AuthenticationFailed("Session ended.")
        return user
