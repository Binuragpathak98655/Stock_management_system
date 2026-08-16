"""Existing purchases were created as immediately-posted documents (their stock
entries already exist in the ledger). Mark them POSTED so the new draft/post
workflow never double-posts them. Also backfill the per-item VAT fields so
existing items remain consistent with the new schema."""
from decimal import Decimal

from django.db import migrations


def mark_posted(apps, schema_editor):
    Purchase = apps.get_model("purchases", "Purchase")
    PurchaseItem = apps.get_model("purchases", "PurchaseItem")

    for purchase in Purchase.objects.all():
        if not purchase.status or purchase.status == "DRAFT":
            purchase.status = "POSTED"
            purchase.taxable_amount = (purchase.subtotal or Decimal("0")) - (purchase.discount or Decimal("0"))
            purchase.save(update_fields=["status", "taxable_amount"])

    for item in PurchaseItem.objects.select_related("purchase").all():
        if item.vat_rate is None:
            item.vat_rate = item.purchase.tax_rate or Decimal("0")
        if item.discount_percent is None:
            item.discount_percent = Decimal("0")
        if item.taxable_amount is None:
            item.taxable_amount = (item.quantity * item.unit_price) - item.discount_amount
        if item.vat_amount is None:
            item.vat_amount = (item.taxable_amount * item.vat_rate) / Decimal("100")
        item.save(update_fields=["vat_rate", "discount_percent", "taxable_amount", "vat_amount"])


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("purchases", "0002_purchase_status_purchase_taxable_amount_and_more"),
    ]

    operations = [
        migrations.RunPython(mark_posted, noop),
    ]