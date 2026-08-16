"""Backfill transaction_date from created_at so existing ledger entries keep
their original dates (the new field defaults to today otherwise)."""
from django.db import migrations


def backfill_dates(apps, schema_editor):
    StockTransaction = apps.get_model("inventory", "StockTransaction")
    for entry in StockTransaction.objects.all():
        if not entry.transaction_date and entry.created_at:
            entry.transaction_date = entry.created_at.date()
            entry.save(update_fields=["transaction_date"])


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0002_stocktransaction_reference_number_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_dates, noop),
    ]