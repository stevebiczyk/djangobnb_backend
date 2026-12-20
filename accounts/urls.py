from django.urls import path
from dj_rest_auth.views import PasswordChangeView
from rest_framework_simplejwt.views import TokenVerifyView

from . import api, auth

urlpatterns = [
    path("token/verify/", TokenVerifyView.as_view(), name="token_verify"),
    path("password/change/", PasswordChangeView.as_view(), name="rest_password_change"),
    path("login/", auth.Login.as_view(), name="rest_login"),
    path("register/", auth.Register.as_view(), name="rest_register"),
    path("logout/", auth.Logout.as_view(), name="rest_logout"),
    path("user/", auth.Me.as_view()),
    path("token/", auth.Login.as_view(), name="token_obtain_pair"),
    path("token/refresh/", auth.Refresh.as_view(), name="token_refresh"),
    path("verify/resend/", auth.RequestLink.as_view(), {"purpose": "verify"}),
    path("verify/", auth.Confirm.as_view(), {"purpose": "verify"}),
    path("password/reset/", auth.RequestLink.as_view(), {"purpose": "reset"}),
    path("password/reset/confirm/", auth.Confirm.as_view(), {"purpose": "reset"}),
    path("<uuid:pk>/", api.landlord_details, name="landlord_details"),
]
