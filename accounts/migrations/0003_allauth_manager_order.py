from django.db import migrations


class Migration(migrations.Migration):
    # allauth lowercases emails through User.objects. The initial migration
    # only exposes customObjects until our second migration runs.
    dependencies = [("accounts", "0002_alter_user_managers_alter_user_avatar_and_more")]
    run_before = [("account", "0006_emailaddress_lower")]
    operations = []
