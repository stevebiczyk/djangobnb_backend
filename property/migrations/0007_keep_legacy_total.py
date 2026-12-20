from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("property", "0006_reconcile_price")]
    operations = [
        migrations.RenameField(model_name="reservation", old_name="total_price",
                               new_name="legacy_total"),
    ]
