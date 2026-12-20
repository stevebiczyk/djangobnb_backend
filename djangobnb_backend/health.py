from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@never_cache
@require_safe
def readiness(request):
    """No credentials, hostnames or exception details in the public response."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM property_property LIMIT 1")
        cache.get("bnb-readiness")
        if not Path(settings.MEDIA_ROOT).is_dir():
            raise OSError
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})
