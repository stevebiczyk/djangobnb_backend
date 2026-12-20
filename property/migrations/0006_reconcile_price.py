from django.db import migrations


def reconcile_price(apps, schema_editor):
    # 0003 changed only Django's state. Older databases may already match it.
    table = apps.get_model("property", "Property")._meta.db_table
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        columns = {c.name for c in connection.introspection.get_table_description(cursor, table)}
    prices = columns & {"price", "price_per_night"}
    if prices == {"price_per_night"}:
        return
    if prices != {"price"}:
        raise RuntimeError("Inspect the property price columns before continuing")
    schema_editor.execute(
        f"ALTER TABLE {schema_editor.quote_name(table)} RENAME COLUMN price TO price_per_night"
    )


class Migration(migrations.Migration):
    dependencies = [("property", "0005_property_favorited")]
    # Reversing to 0005 must still leave the column expected by its model state.
    operations = [migrations.RunPython(reconcile_price, migrations.RunPython.noop)]

