from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from django.conf import settings
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils.crypto import salted_hmac
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from dj_rest_auth.registration.serializers import RegisterSerializer
from dj_rest_auth.views import LoginView
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .models import User
from .tokens import RotateSession


class AccountThrottle(SimpleRateThrottle):
    scope = "account"

    def get_cache_key(self, request, view):
        email = str(request.data.get("email", "")).strip().lower()
        if not email:
            return None
        digest = salted_hmac("account-throttle", email).hexdigest()
        return f"auth:{type(view).__name__}:{digest}"


class SourceThrottle(SimpleRateThrottle):
    scope = "auth_source"

    def get_cache_key(self, request, view):
        return f"auth-source:{type(view).__name__}:{request.META.get('REMOTE_ADDR')}"


class PublicAccount:
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AccountThrottle, SourceThrottle]


class Login(PublicAccount, LoginView):
    pass


def send_link(user, purpose):
    if purpose == "verify":
        address, _ = EmailAddress.objects.get_or_create(
            user=user, email=user.email, defaults={"primary": True}
        )
        if address.verified:
            return
        key = EmailConfirmationHMAC(address).key
        subject = "Verify your Django BnB email"
    else:
        if not user.has_usable_password():
            return
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        key = f"{uid}/{default_token_generator.make_token(user)}"
        subject = "Reset your Django BnB password"
    # A fragment keeps the single-use key out of request and referral logs.
    url = f"{settings.FRONTEND_URL}/account/{purpose}#{key}"
    send_mail(subject, f"{subject}\n\n{url}\n\nIgnore this email if you did not request it.",
              settings.DEFAULT_FROM_EMAIL, [user.email])


class EmailRegistration(RegisterSerializer):
    # The custom User model has no username field.
    username = None


class Register(PublicAccount, APIView):
    def post(self, request):
        email = serializers.EmailField().run_validation(request.data.get("email")).lower()
        if not User.objects.filter(email__iexact=email).exists():
            data = request.data.copy()
            data["email"] = email
            serializer = EmailRegistration(data=data, context={"request": request})
            serializer.is_valid(raise_exception=True)
            with transaction.atomic():
                user = serializer.save(request)
            send_link(user, "verify")
        return Response({"detail": "Check your email or request a fresh verification link."}, status=201)


class RequestLink(PublicAccount, APIView):
    def post(self, request, purpose):
        email = serializers.EmailField().run_validation(request.data.get("email"))
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user:
            send_link(user, purpose)
        return Response({"detail": "If eligible, the address will receive a link."})


class Confirm(PublicAccount, APIView):
    @transaction.atomic
    def post(self, request, purpose):
        key = serializers.CharField(max_length=512).run_validation(request.data.get("key"))
        invalid = ValidationError({"detail": "This link is invalid or has expired."})
        if purpose == "verify":
            confirmation = EmailConfirmationHMAC.from_key(key)
            if not confirmation or not confirmation.confirm(request):
                raise invalid
        else:
            try:
                uid, token = key.split("/", 1)
                user = User.objects.select_for_update().get(
                    pk=urlsafe_base64_decode(uid).decode(), is_active=True)
            except (ValueError, User.DoesNotExist, DjangoValidationError):
                raise invalid
            if not default_token_generator.check_token(user, token):
                raise invalid
            form = SetPasswordForm(user, request.data)
            if not form.is_valid():
                raise ValidationError(form.errors)
            form.save()
            for issued in OutstandingToken.objects.filter(user=user):
                BlacklistedToken.objects.get_or_create(token=issued)
        return Response({"detail": "Done. You can now log in."})


class Refresh(PublicAccount, TokenRefreshView):
    serializer_class = RotateSession

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        try:
            raw = serializers.CharField().run_validation(request.data.get("refresh"))
            token = RefreshToken(raw)
            # Serialize concurrent rotations. The parent validates again after the lock.
            OutstandingToken.objects.select_for_update().get(jti=token["jti"])
            if not EmailAddress.objects.filter(user_id=token["user_id"], verified=True,
                                               primary=True).exists():
                raise AuthenticationFailed()
            return super().post(request, *args, **kwargs)
        except (TokenError, KeyError, OutstandingToken.DoesNotExist, User.DoesNotExist):
            raise InvalidToken()


class Logout(PublicAccount, APIView):
    def post(self, request):
        try:
            RefreshToken(serializers.CharField().run_validation(request.data.get("refresh"))).blacklist()
        except TokenError:
            pass
        return Response(status=204)


class Me(APIView):
    def get(self, request):
        return Response({"id": request.user.pk})
