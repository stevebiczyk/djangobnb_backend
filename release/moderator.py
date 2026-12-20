"""Run through manage.py shell on a newly seeded loopback rehearsal only."""
import os
from django.conf import settings
from django.db import connection
from django.contrib.auth.models import Permission
from accounts.models import User

if (settings.PRODUCTION or connection.settings_dict["NAME"] != "bnb_stage"
        or connection.settings_dict["HOST"] != "127.0.0.1"
        or not User.objects.filter(email="guest1@demo.example.test").exists()):
    raise RuntimeError("Use the private local rehearsal after seeding.")
user = User.objects.create_user(email="moderator@demo.example.test", name="Demo Moderator",
                                is_staff=True, password=os.environ["BNB_DEMO_PASSWORD"])
user.user_permissions.set(Permission.objects.filter(
    content_type__app_label="property",
    codename__in=["view_review", "change_review", "view_reviewreport", "change_reviewreport"]))
