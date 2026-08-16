"""Purchase service layer.

Owns all purchase business rules: calculation, draft creation, posting,
cancellation, returns and payments. Stock changes are ONLY made through
inventory.services.create_stock_transaction inside transaction.atomic()
blocks, and every posting/cancel/return re-verifies the purchase status
with select_for_update() so concurrent requests cannot double-post.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction as db_transaction
from django.utils import timezone

from accounts.models import AuditLog
from billing.services import (
    DEFAULT_VAT_RATE,
    _money,
    amount_to_words,
    bs_date_string,
    calculate_bill_totals,
    calculate_line,
    item_snapshot,
    next_invoice_number,
)
from company.services import get_active_company, get_active_financial_year, validate_transaction_date
from inventory.models import StockTransaction
from inventory.services import create_stock_transaction
from suppliers.models import SupplierPayment

from .models import Purchase, PurchaseItem, PurchaseReturn

MONEY = Decimal("0.01")
QTY = Decimal("0.001")


def _qty(value):
    return Decimal(value).quantize(QTY, rounding=ROUND_HALF_UP)


def next_invoice_no(company=None, financial_year=None):
    from billing.models import DocumentSequence
    from billing.services import next_document_number

    prefix = (company.invoice_prefix if company and company.invoice_prefix else "PUR-")
    return next_document_number(
        company,
        DocumentSequence.PURCHASE,
        financial_year=financial_year,
        prefix=prefix,
        seed_model=Purchase,
    )


def calculate_purchase_item(quantity, unit_cost, discount_percent=0, vat_rate=0):
    """Financial breakdown of a single purchase line, server-side only.

    Delegates to the shared billing engine (billing.services.calculate_line).
    """
    return calculate_line(quantity, unit_cost, discount_percent=discount_percent, vat_rate=vat_rate)


def calculate_purchase_totals(item_breakdowns, extra_discount=0):
    """Purchase-level totals (shared billing engine)."""
    return calculate_bill_totals(item_breakdowns, extra_discount=extra_discount)


def create_purchase(
    request,
    supplier,
    purchase_date,
    items,
    discount=0,
    tax_rate=DEFAULT_VAT_RATE,
    paid_amount=0,
    note="",
    payment_mode="CASH",
    party_pan="",
    reference_number="",
    terms="",
    invoice_time="",
):
    """Create a DRAFT purchase with items. Drafts NEVER affect stock.

    items: list of dicts {product, quantity, unit_price, discount_percent=0,
           vat_rate=tax_rate, hs_code, description, unit, package_quantity,
           package_unit}. Optional snapshot fields fall back to current
           Product data; once stored they are frozen for historical invoices.

    reference_number is the supplier's own invoice number (e.g. 4297).
    Totals are ALWAYS recomputed server-side — submitted totals are ignored.
    """
    with db_transaction.atomic():
        company = get_active_company(request)
        financial_year = get_active_financial_year(request, company)
        validate_transaction_date(purchase_date, financial_year)
        invoice_no = next_invoice_no(company, financial_year)
        breakdowns = []
        for raw in items:
            product = raw["product"]
            quantity = _qty(raw["quantity"])
            unit_cost = _money(raw["unit_price"])
            disc_pct = Decimal(raw.get("discount_percent") or 0)
            vat_rate = Decimal(raw.get("vat_rate") if raw.get("vat_rate") is not None else tax_rate or 0)
            breakdowns.append((product, quantity, unit_cost, disc_pct, vat_rate, item_snapshot(product, raw), calculate_purchase_item(quantity, unit_cost, disc_pct, vat_rate)))

        totals = calculate_purchase_totals([b[6] for b in breakdowns], extra_discount=discount)
        paid_amount = _money(paid_amount or 0)
        if paid_amount < 0:
            raise ValueError("Paid amount cannot be negative.")
        if paid_amount > totals["grand_total"]:
            raise ValueError("Paid amount cannot exceed the grand total.")

        purchase = Purchase.objects.create(
            invoice_no=invoice_no,
            supplier=supplier,
            purchase_date=purchase_date,
            company=company,
            financial_year=financial_year,
            invoice_date_bs=bs_date_string(purchase_date),
            invoice_time=(invoice_time or "").strip(),
            party_pan=(party_pan or supplier.pan_vat_number or "").strip(),
            reference_number=(reference_number or "").strip(),
            payment_mode=payment_mode or "CASH",
            amount_in_words=amount_to_words(totals["grand_total"]),
            terms=terms or "",
            status=Purchase.Status.DRAFT,
            subtotal=totals["subtotal"],
            discount=totals["discount"],
            taxable_amount=totals["taxable_amount"],
            tax_rate=_money(tax_rate or 0),
            tax=totals["vat_amount"],
            grand_total=totals["grand_total"],
            paid_amount=paid_amount,
            note=note,
            created_by=request.user if request else None,
        )
        for product, quantity, unit_cost, disc_pct, vat_rate, snap, b in breakdowns:
            PurchaseItem.objects.create(
                purchase=purchase,
                product=product,
                hs_code=snap["hs_code"],
                description=snap["description"],
                quantity=quantity,
                unit=snap["unit"],
                package_quantity=snap["package_quantity"],
                package_unit=snap["package_unit"],
                unit_price=unit_cost,
                discount_percent=_money(disc_pct),
                discount_amount=b["discount_amount"],
                taxable_amount=b["taxable_amount"],
                vat_rate=_money(vat_rate),
                vat_amount=b["vat_amount"],
                line_total=b["line_total"],
            )
        purchase.refresh_payment_status()
        AuditLog.record(
            "PURCHASE_CREATED",
            user=request.user if request else None,
            object_ref=invoice_no,
            details={"status": "DRAFT", "supplier": supplier.name, "grand_total": str(totals["grand_total"])},
        )
        return purchase


@db_transaction.atomic
def post_purchase(purchase, created_by=None):
    """Post a draft purchase: creates PURCHASE stock entries and marks it POSTED.

    Safe against concurrent double-posting (select_for_update + status re-check).
    """
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    if purchase.status != Purchase.Status.DRAFT:
        raise ValueError(f"Purchase {purchase.invoice_no} is {purchase.get_status_display()}; only draft purchases can be posted.")
    validate_transaction_date(purchase.purchase_date, purchase.financial_year)

    items = list(purchase.items.select_related("product").all())
    if not items:
        raise ValueError("Purchase has no items to post.")

    for item in items:
        if item.quantity <= 0 or item.unit_price < 0:
            raise ValueError(f"Invalid line for {item.product.name}: quantity must be positive and cost non-negative.")
        create_stock_transaction(
            item.product,
            StockTransaction.PURCHASE,
            item.quantity,
            unit_cost=item.unit_price,
            reference=purchase,
            reference_number=purchase.invoice_no,
            note=f"Purchase {purchase.invoice_no}",
            created_by=created_by,
            transaction_date=purchase.purchase_date,
        )

    purchase.status = Purchase.Status.POSTED
    purchase.save(update_fields=["status", "updated_at"])

    from accounting.integration import post_payment_voucher, post_purchase_voucher

    post_purchase_voucher(purchase, created_by=created_by)

    if purchase.paid_amount > 0:
        payment_methods = [m[0] for m in SupplierPayment.PAYMENT_METHODS]
        payment = SupplierPayment.objects.create(
            supplier=purchase.supplier,
            amount=purchase.paid_amount,
            payment_date=purchase.purchase_date or timezone.localdate(),
            payment_method=purchase.payment_mode if purchase.payment_mode in payment_methods else "CASH",
            note=f"Payment for {purchase.invoice_no}",
            created_by=created_by,
        )
        post_payment_voucher(payment, created_by=created_by)

    AuditLog.record(
        "PURCHASE_POSTED",
        user=created_by,
        object_ref=purchase.invoice_no,
        details={"items": len(items), "grand_total": str(purchase.grand_total)},
    )
    return purchase


@db_transaction.atomic
def cancel_purchase(purchase, created_by=None):
    """Cancel a POSTED purchase by creating reversing PURCHASE_RETURN entries.

    Historical ledger entries are NEVER deleted — the reversal is a new entry.
    """
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    if purchase.status != Purchase.Status.POSTED:
        raise ValueError(f"Purchase {purchase.invoice_no} is {purchase.get_status_display()}; only posted purchases can be cancelled.")
    if purchase.returns.exists():
        raise ValueError("This purchase has returns and cannot be cancelled. Return the remaining quantity instead.")
    validate_transaction_date(purchase.purchase_date, purchase.financial_year)

    items = list(purchase.items.select_related("product").all())
    for item in items:
        create_stock_transaction(
            item.product,
            StockTransaction.PURCHASE_RETURN,
            item.quantity,
            unit_cost=item.unit_price,
            reference=purchase,
            reference_number=purchase.invoice_no,
            note=f"Purchase {purchase.invoice_no} cancelled",
            created_by=created_by,
            transaction_date=purchase.purchase_date,
        )

    # Reverse any payments recorded against this purchase: a cancelled
    # document must not leave a phantom payable/credit on the supplier's account.
    from accounting.integration import cancel_payment_voucher, cancel_purchase_voucher

    for payment in SupplierPayment.objects.filter(
        supplier=purchase.supplier, note=f"Payment for {purchase.invoice_no}"
    ):
        cancel_payment_voucher(payment, created_by=created_by)
        payment.delete()
    cancel_purchase_voucher(purchase, created_by=created_by)
    purchase.status = Purchase.Status.CANCELLED
    purchase.paid_amount = Decimal("0")
    purchase.payment_status = Purchase.PaymentStatus.UNPAID
    purchase.save(update_fields=["status", "paid_amount", "payment_status", "updated_at"])

    AuditLog.record(
        "PURCHASE_CANCELLED",
        user=created_by,
        object_ref=purchase.invoice_no,
        details={"items": len(items), "grand_total": str(purchase.grand_total)},
    )
    return purchase


@db_transaction.atomic
def create_purchase_return(purchase, product, quantity, reason, created_by=None):
    """Return goods from a posted purchase. Server-side limits:

    - only POSTED purchases can be returned
    - quantity must be positive
    - cannot return more than the remaining returnable quantity
    """
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    if purchase.status != Purchase.Status.POSTED:
        raise ValueError(f"Purchase {purchase.invoice_no} is {purchase.get_status_display()}; returns are only allowed on posted purchases.")
    validate_transaction_date(purchase.purchase_date, purchase.financial_year)

    item = purchase.items.filter(product=product).first()
    if not item:
        raise ValueError("Product is not part of this purchase.")
    quantity = _qty(quantity)
    if quantity <= 0:
        raise ValueError("Return quantity must be greater than zero.")
    already = sum(r.quantity for r in purchase.returns.filter(product=product))
    remaining = item.quantity - already
    if quantity > remaining:
        raise ValueError(f"Return quantity exceeds the remaining returnable quantity ({remaining}).")

    ret = PurchaseReturn.objects.create(
        purchase=purchase,
        product=product,
        quantity=quantity,
        amount=_money(quantity * (item.line_total / item.quantity)),
        reason=reason,
        created_by=created_by,
    )
    create_stock_transaction(
        product,
        StockTransaction.PURCHASE_RETURN,
        quantity,
        unit_cost=item.unit_price,
        reference=ret,
        reference_number=purchase.invoice_no,
        note=f"Purchase return {purchase.invoice_no}",
        created_by=created_by,
        transaction_date=ret.return_date,
    )

    from accounting.integration import post_purchase_return_voucher

    post_purchase_return_voucher(ret, created_by=created_by)

    # A purchase whose items are all fully returned becomes RETURNED.
    fully_returned = all(
        item.quantity <= sum(r.quantity for r in purchase.returns.filter(product=item.product))
        for item in purchase.items.all()
    )
    if fully_returned:
        purchase.status = Purchase.Status.RETURNED
        purchase.save(update_fields=["status", "updated_at"])

    AuditLog.record(
        "PURCHASE_RETURNED",
        user=created_by,
        object_ref=purchase.invoice_no,
        details={"product": product.name, "quantity": str(quantity)},
    )
    return ret


def delete_purchase(purchase):
    """Only DRAFT purchases can be deleted (they have no ledger effect yet).
    Posted/cancelled purchases are financial history and must be cancelled, never deleted."""
    with db_transaction.atomic():
        purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
        if purchase.status != Purchase.Status.DRAFT:
            raise ValueError("Only draft purchases can be deleted. Use cancel for posted purchases.")
        purchase.delete()


@db_transaction.atomic
def record_purchase_payment(purchase, amount, payment_date, payment_method, created_by=None):
    if purchase.status in (Purchase.Status.DRAFT, Purchase.Status.CANCELLED):
        raise ValueError("Cannot record a payment on a draft or cancelled purchase.")
    validate_transaction_date(payment_date, purchase.financial_year)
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
    from accounting.integration import post_payment_voucher

    post_payment_voucher(payment, created_by=created_by)
    purchase.paid_amount += amount
    purchase.save(update_fields=["paid_amount", "updated_at"])
    purchase.refresh_payment_status()
    return payment