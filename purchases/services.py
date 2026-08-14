from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import transaction as db_transaction
from django.utils import timezone

from inventory.models import StockTransaction
from inventory.services import process_purchase, purchase_return_stock
from suppliers.models import SupplierPayment

from .models import Purchase, PurchaseItem, PurchaseReturn


def delete_purchase(purchase):
    """Delete a purchase and reverse its stock ledger entries."""
    with db_transaction.atomic():
        ct = ContentType.objects.get_for_model(purchase)
        StockTransaction.objects.filter(reference_type=ct, reference_id=purchase.pk).delete()
        purchase.delete()


def next_invoice_no():
    last = Purchase.objects.order_by("-id").first()
    if not last:
        return "PUR-0001"
    try:
        return f"PUR-{int(last.invoice_no.split('-')[-1]) + 1:04d}"
    except (ValueError, IndexError):
        return f"PUR-{last.pk + 1:04d}"


def create_purchase(request, supplier, purchase_date, items, discount=0, tax_rate=0, paid_amount=0, note=""):
    """items: list of dicts {product, quantity, unit_price}."""
    with db_transaction.atomic():
        purchase = Purchase.objects.create(
            invoice_no=next_invoice_no(),
            supplier=supplier,
            purchase_date=purchase_date,
            discount=discount,
            tax_rate=tax_rate,
            paid_amount=paid_amount,
            note=note,
            created_by=request.user if request else None,
        )
        process_purchase(
            purchase,
            [(item["product"], item["quantity"], item["unit_price"]) for item in items],
            created_by=request.user if request else None,
        )
        purchase.refresh_payment_status()
        if paid_amount > 0:
            SupplierPayment.objects.create(
                supplier=supplier,
                amount=paid_amount,
                payment_date=purchase_date or timezone.localdate(),
                payment_method="CASH",
                note=f"Payment for {purchase.invoice_no}",
                created_by=request.user if request else None,
            )
    return purchase


@db_transaction.atomic
def record_purchase_payment(purchase, amount, payment_date, payment_method, created_by=None):
    if amount > purchase.due_amount:
        raise ValueError(f"Payment exceeds the due amount ({purchase.due_amount}).")
    payment = SupplierPayment.objects.create(
        supplier=purchase.supplier,
        amount=amount,
        payment_date=payment_date,
        payment_method=payment_method,
        note=f"Payment for {purchase.invoice_no}",
        created_by=created_by,
    )
    purchase.paid_amount += amount
    purchase.save(update_fields=["paid_amount"])
    purchase.refresh_payment_status()
    return payment


def create_purchase_return(purchase, product, quantity, reason, created_by=None):
    with db_transaction.atomic():
        item = purchase.items.filter(product=product).first()
        if not item:
            raise ValueError("Product is not part of this purchase.")
        quantity = Decimal(quantity)
        already = sum(r.quantity for r in purchase.returns.filter(product=product))
        if quantity > item.quantity - already:
            raise ValueError("Return quantity exceeds the remaining purchased quantity.")
        unit_price = item.unit_price
        ret = PurchaseReturn.objects.create(
            purchase=purchase,
            product=product,
            quantity=quantity,
            amount=quantity * unit_price,
            reason=reason,
            created_by=created_by,
        )
        purchase_return_stock(product, quantity, purchase_return=ret, created_by=created_by)
    return ret