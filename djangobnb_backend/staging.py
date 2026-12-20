"""Local staging only. Use TLS on loopback and keep all mail offline."""
from .settings import *

if not PRODUCTION or FRONTEND_URL != "https://127.0.0.1:3701" or WEBSITE_URL != "https://127.0.0.1:8701":
    raise RuntimeError("Use the loopback staging origins")
EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
ROOT_URLCONF = "djangobnb_backend.staging_urls"
