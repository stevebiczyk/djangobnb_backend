from allauth.account.models import EmailAddress
"""Run only inside the disposable baseline service via manage.py shell."""
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image

from accounts.models import User
from property.models import Property

if settings.DATABASES["default"]["NAME"] != "bnb_baseline":
    raise RuntimeError("Synthetic data requires the isolated baseline database")

for role in ("guest", "host"):
    user, created = User.objects.get_or_create(email=f"{role}@example.test", defaults={"name": role.title()})
    if created:
        user.set_password("Synthetic-Only-248!")
        user.save()
    EmailAddress.objects.update_or_create(user=user, email=user.email, defaults={"verified": True, "primary": True})
home, created = Property.objects.get_or_create(
    landlord=user, title="Baseline Cottage",
    defaults=dict(description="Synthetic test accommodation", price=120, bedrooms=1,
                  bathrooms=1, guests=2, category="cabins", country="UK", country_code="GB"),
)
if created:
    buffer = BytesIO()
    Image.new("RGB", (640, 400), "#326858").save(buffer, format="JPEG")
    home.image.save("baseline.jpg", ContentFile(buffer.getvalue()))

