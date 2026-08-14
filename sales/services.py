from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import transaction as db_transaction
from django.utils import timezone

from customers.models import CustomerPayment
from inventory.models import StockTransaction
from inventory.services import process_sale, sale_return_stock

from .models import Sale, SaleReturn


def next_invoice_no():
    last = Sale.objects.order_by("-id").first()
    if not last:
        return "SAL-0001"
    try:
        return f"SAL-{int(last.invoice_no.split('-')[-1]) + 1:04d}"
    except (ValueError, IndexError):
        return f"SAL-{last.pk + 1:04d}"


def create_sale(request, customer, sale_date, items, discount=0, tax_rate=0, paid_amount=0, note=""):
    """items: list of dicts {product, quantity, unit_price}. Stock is deducted atomically."""
    with db_transaction.atomic():
        sale = Sale.objects.create(
            invoice_no=next_invoice_no(),
            customer=customer,
            sale_date=sale_date,
            discount=discount,
            tax_rate=tax_rate,
            paid_amount=paid_amount,
            note=note,
            created_by=request.user if request else None,
        )
        process_sale(
            sale,
            [(item["product"], item["quantity"], item["unit_price"]) for item in items],
            created_by=request.user if request else None,
        )
        sale.refresh_payment_status()
        if paid_amount > 0:
            CustomerPayment.objects.create(
                customer=customer,
                amount=paid_amount,
                payment_date=sale_date or timezone.localdate(),
                payment_method="CASH",
                note=f"Payment for {sale.invoice_no}",
                created_by=request.user if request else None,
            )
    return sale


@db_transaction.atomic
def record_sale_payment(sale, amount, payment_date, payment_method, created_by=None):
    if amount > sale.due_amount:
        raise ValueError(f"Payment exceeds the due amount ({sale.due_amount}).")
    payment = CustomerPayment.objects.create(
        customer=sale.customer,
        amount=amount,
        payment_date=payment_date,
        payment_method=payment_method,
        note=f"Payment for {sale.invoice_no}",
        created_by=created_by,
    )
    sale.paid_amount += amount
    sale.save(update_fields=["paid_amount"])
    sale.refresh_payment_status()
    return payment


def create_sale_return(sale, product, quantity, reason, created_by=None):
    with db_transaction.atomic():
        item = sale.items.filter(product=product).first()
        if not item:
            raise ValueError("Product is not part of this sale.")
        quantity = Decimal(quantity)
        already = sum(r.quantity for r in sale.returns.filter(product=product))
        if quantity > item.quantity - already:
            raise ValueError("Return quantity exceeds the remaining sold quantity.")
        unit_price = item.unit_price
        ret = SaleReturn.objects.create(
            sale=sale,
            product=product,
            quantity=quantity,
            amount=quantity * unit_price,
            reason=reason,
            created_by=created_by,
        )
        sale_return_stock(product, quantity, sale_return=ret, created_by=created_by)
    return ret


def delete_sale(sale):
    """Delete a sale and reverse its stock ledger entries."""
    with db_transaction.atomic():
        ct = ContentType.objects.get_for_model(sale)
        StockTransaction.objects.filter(reference_type=ct, reference_id=sale.pk).delete()
        sale.delete()