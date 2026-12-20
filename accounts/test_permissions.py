from django.core import mail
from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from chat.models import Conversation
from property.models import Property
from .models import User


class PermissionTests(APITestCase):
    def test_owner_and_participant_boundaries(self):
        a = User.objects.create_user(email="a@example.test")
        b = User.objects.create_user(email="b@example.test")
        home = Property.objects.create(landlord=a, title="Private edit", guests=2, price=100,
                                       bedrooms=1, bathrooms=1, image="home.jpg")
        room = Conversation.objects.create()
        room.participants.add(a)
        path = f"/api/properties/{home.pk}/"
        chat = f"/api/chat/{room.pk}/"
        self.assertIn(self.client.patch(path, {"price": 110}).status_code, (401, 403))
        self.assertEqual(self.client.get("/api/properties/?is_favorites=true").status_code, 401)
        self.assertEqual(set(self.client.get(f"/api/auth/{a.pk}/").json()), {"id", "name", "avatar_url"})
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(b)}")
        self.assertEqual(self.client.patch(path, {"price": 110}).status_code, 403)
        self.assertEqual(self.client.get(chat).status_code, 404)
        self.assertEqual(self.client.get("/api/chat/").json(), [])
        self.client.post(path + "toggle_favorite/")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(a)}")
        self.assertEqual(self.client.get("/api/properties/?is_favorites=true").json()["data"], [])
        self.assertEqual(self.client.get(chat).status_code, 200)
        self.assertEqual(self.client.patch(path, {"price": 120, "landlord": str(b.pk)}).status_code, 200)
        home.refresh_from_db()
        self.assertEqual((home.price, home.landlord), (120, a))


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class AccountTests(APITestCase):
    def post(self, path, **body):
        return self.client.post("/api/auth/" + path + "/", body, format="json")

    def test_account_lifecycle(self):
        email = "flow@example.test"
        pw = "Synthetic-Only-248!"
        self.assertEqual(self.post("register", email=email, password1=pw, password2=pw).status_code, 201)
        self.assertEqual(self.post("token", email=email, password=pw).status_code, 400)
        key = mail.outbox[-1].body.split("#")[1].split()[0]
        self.assertEqual(self.post("verify", key=key).status_code, 200)
        self.assertEqual(self.post("verify", key=key).status_code, 400)
        pair = self.post("login", email=email, password=pw).json()
        rotated = self.post("token/refresh", refresh=pair["refresh"]).json()
        self.assertNotEqual(pair["refresh"], rotated["refresh"])
        self.assertEqual(self.post("token/refresh", refresh=pair["refresh"]).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + rotated["access"])
        self.assertEqual(self.client.get("/api/auth/user/").status_code, 200)
        self.assertEqual(self.post("logout", refresh=rotated["refresh"]).status_code, 204)
        self.assertEqual(self.client.get("/api/auth/user/").status_code, 401)
        self.client.credentials()
        self.assertEqual(self.post("token/refresh", refresh=rotated["refresh"]).status_code, 401)
        pair = self.post("login", email=email, password=pw).json()
        result = self.post("password/reset", email=email)
        self.assertEqual(result.json(), self.post("password/reset", email="absent@example.test").json())
        reset = mail.outbox[-1].body.split("#")[1].split()[0]
        new = "Replacement-Only-384!"
        data = dict(key=reset, new_password1=new, new_password2=new)
        self.assertEqual(self.post("password/reset/confirm", **data).status_code, 200)
        self.assertEqual(self.post("password/reset/confirm", **data).status_code, 400)
        self.assertEqual(self.post("token/refresh", refresh=pair["refresh"]).status_code, 401)
        self.assertEqual(self.post("login", email=email, password=new).status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + pair["access"])
        self.assertEqual(self.client.get("/api/auth/user/").status_code, 401)

    def test_throttle(self):
        for _ in range(5):
            self.assertEqual(self.post("verify/resend", email="limit@example.test").status_code, 200)
        self.assertEqual(self.post("verify/resend", email="limit@example.test").status_code, 429)
