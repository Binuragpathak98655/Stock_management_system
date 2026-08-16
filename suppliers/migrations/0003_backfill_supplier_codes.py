"""Backfill supplier_code for suppliers created before the code feature existed."""
from django.db import migrations


def backfill_codes(apps, schema_editor):
    Supplier = apps.get_model("suppliers", "Supplier")
    for idx, supplier in enumerate(Supplier.objects.order_by("id"), start=1):
        if not supplier.supplier_code:
            supplier.supplier_code = f"SUP-{idx:04d}"
            supplier.save(update_fields=["supplier_code"])


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("suppliers", "0002_supplier_credit_limit_supplier_mobile_supplier_notes_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_codes, noop),
    ]