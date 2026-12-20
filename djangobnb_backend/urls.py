from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from .health import readiness

urlpatterns = [
    path("health/ready/", readiness),
    path('admin/', admin.site.urls),
    path('api/properties/', include('property.urls')),  # Include properties app URLs
    path('api/auth/', include('accounts.urls')),  # Include accounts app URLs
    path('api/chat/', include('chat.urls')),  # Include chat app URLs
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
