import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "djangobnb_backend.settings")
django_asgi_application = get_asgi_application()

# Import model-dependent routing after Django has populated the app registry.
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.conf import settings

from chat import routing
from chat.token_auth import TokenAuthMiddleware

application = ProtocolTypeRouter({
    "http": django_asgi_application,
    "websocket": OriginValidator(
        TokenAuthMiddleware(URLRouter(routing.websocket_urlpatterns)),
        settings.CORS_ALLOWED_ORIGINS,
    ),
})
