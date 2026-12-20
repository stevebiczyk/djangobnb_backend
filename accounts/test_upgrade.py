from allauth.account.models import EmailAddress
from io import BytesIO
from tempfile import TemporaryDirectory

from channels.testing import WebsocketCommunicator
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from chat.models import Conversation
from djangobnb_backend.asgi import application


class UpgradeTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            name="Guest", email="upgrade@example.test", password="Synthetic-Only-248!"
        )
        EmailAddress.objects.create(user=self.user, email=self.user.email, verified=True, primary=True)
        self.room = Conversation.objects.create()
        self.room.participants.add(self.user)
        self.token = str(AccessToken.for_user(self.user))

    def test_login_refresh_and_upload(self):
        client = APIClient()
        response = client.post("/api/auth/login/", {
            "email": self.user.email, "password": "Synthetic-Only-248!"
        }, format="json")
        self.assertEqual(response.status_code, 200)
        refreshed = client.post("/api/auth/token/refresh/", {
            "refresh": response.json()["refresh"]
        }, format="json")
        self.assertEqual(refreshed.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION="Bearer " + refreshed.json()["access"])
        data = BytesIO()
        Image.new("RGB", (8, 8)).save(data, format="PNG")
        with TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            response = client.post("/api/properties/create/", {
                "title": "Test", "description": "Upload check", "category": "cabins",
                "country": "UK", "country_code": "GB", "guests": 2, "bedrooms": 1,
                "bathrooms": 1, "price": 120,
                "image": SimpleUploadedFile("sample.png", data.getvalue(), "image/png"),
            })
            self.assertEqual(response.status_code, 200)
            self.assertTrue(self.user.properties.get().image.storage.exists(
                self.user.properties.get().image.name
            ))

    async def test_socket_membership_and_origin(self):
        other = await User.objects.acreate(email="other@example.test")
        outsider = str(AccessToken.for_user(other))
        for origin, token, allowed in [
            (b"http://localhost:3000", self.token, True),
            (b"http://localhost:3000", outsider, False),
            (b"http://localhost:3000", "", False),
            (b"https://unrelated.example", self.token, False),
        ]:
            socket = WebsocketCommunicator(
                application, f"/ws/chat/{self.room.pk}/",
                headers=[(b"origin", origin), (b"cookie", f"session_access_token={token}".encode())],
            )
            connected, _ = await socket.connect(timeout=5)
            self.assertEqual(connected, allowed)
            await socket.disconnect()

