"""Sale service layer.

Owns all sale business rules: calculation, draft creation, posting,
cancellation, returns and payments. Stock changes are ONLY made through
inventory.services.create_stock_transaction inside transaction.atomic()
blocks, and every post/cancel/return re-verifies the sale status with
select_for_update() so concurrent requests cannot double-post.

Drafts NEVER touch stock or payments; only post_sale() applies the
stock effect and records payments.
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
from inventory.services import InsufficientStockError, create_stock_transaction, validate_stock_availability
from products.models import Product

from .models import Sale, SaleItem, SaleReturn, SaleReturnItem

MONEY = Decimal("0.01")
QTY = Decimal("0.001")


def _qty(value):
    return Decimal(value).quantize(QTY, rounding=ROUND_HALF_UP)


def next_invoice_no(company=None, financial_year=None):
    from billing.models import DocumentSequence
    from billing.services import next_document_number

    prefix = (company.invoice_prefix if company and company.invoice_prefix else "SAL-")
    return next_document_number(
        company,
        DocumentSequence.SALE,
        financial_year=financial_year,
        prefix=prefix,
        seed_model=Sale,
    )


def next_return_number(company=None):
    from billing.models import DocumentSequence
    from billing.services import next_document_number

    return next_document_number(
        company,
        DocumentSequence.SALES_RETURN,
        seed_model=SaleReturn,
        seed_field="return_number",
    )


def calculate_sale_item(quantity, unit_price, cost_price, discount_percent=0, vat_rate=0):
    """Financial breakdown of a single sale line, server-side only.

    Delegates to the shared billing engine (billing.services.calculate_line).
    """
    if Decimal(cost_price or 0) < 0:
        raise ValueError("Cost price cannot be negative.")
    return calculate_line(quantity, unit_price, discount_percent=discount_percent, vat_rate=vat_rate)


def calculate_sale_totals(item_breakdowns, extra_discount=0):
    """Sale-level totals (shared billing engine)."""
    return calculate_bill_totals(item_breakdowns, extra_discount=extra_discount)


def create_sale(
    request,
    customer,
    sale_date,
    items,
    sale_type=Sale.SaleType.CREDIT,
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
    """Create a DRAFT sale with items. Drafts NEVER affect stock.

    items: list of dicts {product, quantity, unit_price, discount_percent=0,
           vat_rate=tax_rate, hs_code, description, unit, package_quantity,
           package_unit}. Optional snapshot fields fall back to current
           Product data; once stored they are frozen for historical invoices.

    Totals are ALWAYS recomputed server-side — submitted totals are ignored.
    Cash sales are always fully paid: paid_amount is forced to grand_total.
    """
    with db_transaction.atomic():
        company = get_active_company(request)
        financial_year = get_active_financial_year(request, company)
        validate_transaction_date(sale_date, financial_year)
        invoice_no = next_invoice_no(company, financial_year)
        breakdowns = []
        for raw in items:
            product = raw["product"]
            quantity = _qty(raw["quantity"])
            unit_price = _money(raw["unit_price"])
            disc_pct = Decimal(raw.get("discount_percent") or 0)
            vat_rate_line = Decimal(raw.get("vat_rate") if raw.get("vat_rate") is not None else tax_rate or 0)
            cost_price = _money(product.purchase_price)
            breakdowns.append((product, quantity, unit_price, cost_price, disc_pct, vat_rate_line, item_snapshot(product, raw), calculate_sale_item(quantity, unit_price, cost_price, disc_pct, vat_rate_line)))

        totals = calculate_sale_totals([b[7] for b in breakdowns], extra_discount=discount)
        if sale_type == Sale.SaleType.CASH:
            paid_amount = totals["grand_total"]
        else:
            paid_amount = _money(paid_amount or 0)
            if paid_amount < 0:
                raise ValueError("Paid amount cannot be negative.")
            if paid_amount > totals["grand_total"]:
                raise ValueError("Paid amount cannot exceed the grand total.")

        sale = Sale.objects.create(
            invoice_no=invoice_no,
            customer=customer,
            sale_date=sale_date,
            company=company,
            financial_year=financial_year,
            invoice_date_bs=bs_date_string(sale_date),
            invoice_time=(invoice_time or "").strip(),
            party_pan=(party_pan or customer.pan_vat_number or "").strip(),
            reference_number=(reference_number or "").strip(),
            payment_mode=payment_mode or "CASH",
            amount_in_words=amount_to_words(totals["grand_total"]),
            terms=terms or "",
            status=Sale.Status.DRAFT,
            sale_type=sale_type,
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
        for product, quantity, unit_price, cost_price, disc_pct, vat_rate_line, snap, b in breakdowns:
            SaleItem.objects.create(
                sale=sale,
                product=product,
                hs_code=snap["hs_code"],
                description=snap["description"],
                quantity=quantity,
                unit=snap["unit"],
                package_quantity=snap["package_quantity"],
                package_unit=snap["package_unit"],
                unit_price=unit_price,
                unit_cost=cost_price,
                discount_percent=_money(disc_pct),
                discount_amount=b["discount_amount"],
                taxable_amount=b["taxable_amount"],
                vat_rate=_money(vat_rate_line),
                vat_amount=b["vat_amount"],
                line_total=b["line_total"],
            )
        sale.refresh_payment_status()
        AuditLog.record(
            "SALE_CREATED",
            user=request.user if request else None,
            object_ref=invoice_no,
            details={"status": "DRAFT", "customer": customer.name, "grand_total": str(totals["grand_total"])},
        )
        return sale


@db_transaction.atomic
def post_sale(sale, created_by=None):
    """Post a draft sale: validates stock availability, creates SALE stock
    entries, records any advance payment and marks the sale POSTED.

    Safe against concurrent double-posting and overselling:
    - the sale row is locked (select_for_update) and its status re-checked
    - every affected product row is locked before the availability check
    - credit sales are rejected when they exceed the customer's credit limit
    """
    original = sale
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.DRAFT:
        raise ValueError(f"Sale {sale.invoice_no} is {sale.get_status_display()}; only draft sales can be posted.")
    validate_transaction_date(sale.sale_date, sale.financial_year)

    items = list(sale.items.select_related("product").all())
    if not items:
        raise ValueError("Sale has no items to post.")

    products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=[i.product_id for i in items])}
    for item in items:
        if item.quantity <= 0 or item.unit_price < 0:
            raise ValueError(f"Invalid line for {item.product.name}: quantity must be positive and price non-negative.")
        product = products.get(item.product_id)
        if product is None:
            raise ValueError(f"Product {item.product.name} no longer exists.")
        validate_stock_availability(product, item.quantity)

    if sale.sale_type == Sale.SaleType.CREDIT and sale.due_amount > 0 and sale.customer.credit_limit > 0:
        existing_receivable = sale.customer.receivables
        if existing_receivable + sale.due_amount > sale.customer.credit_limit:
            raise ValueError(
                f"Credit limit exceeded for {sale.customer.name}: "
                f"existing due {existing_receivable} + this sale {sale.due_amount} > limit {sale.customer.credit_limit}."
            )

    for item in items:
        create_stock_transaction(
            item.product,
            StockTransaction.SALE,
            item.quantity,
            unit_cost=item.unit_cost,
            reference=sale,
            reference_number=sale.invoice_no,
            note=f"Sale {sale.invoice_no}",
            created_by=created_by,
            transaction_date=sale.sale_date,
        )

    sale.status = Sale.Status.POSTED
    sale.save(update_fields=["status", "updated_at"])

    from accounting.integration import post_receipt_voucher, post_sale_voucher

    post_sale_voucher(sale, created_by=created_by)

    if sale.paid_amount > 0:
        from customers.models import CustomerPayment

        payment_methods = [m[0] for m in CustomerPayment.PAYMENT_METHODS]
        payment = CustomerPayment.objects.create(
            customer=sale.customer,
            amount=sale.paid_amount,
            payment_date=sale.sale_date or timezone.localdate(),
            payment_method=sale.payment_mode if sale.payment_mode in payment_methods else "CASH",
            note=f"Payment for {sale.invoice_no}",
            created_by=created_by,
        )
        post_receipt_voucher(payment, created_by=created_by)
        sale.refresh_payment_status()

    AuditLog.record(
        "SALE_POSTED",
        user=created_by,
        object_ref=sale.invoice_no,
        details={"items": len(items), "grand_total": str(sale.grand_total), "sale_type": sale.sale_type},
    )
    original.refresh_from_db()
    return sale


@db_transaction.atomic
def cancel_sale(sale, created_by=None):
    """Cancel a POSTED sale by creating reversing SALE_RETURN entries.

    Historical ledger entries are NEVER deleted — the reversal is a new entry.
    Sales with returns cannot be cancelled.
    """
    original = sale
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.POSTED:
        raise ValueError(f"Sale {sale.invoice_no} is {sale.get_status_display()}; only posted sales can be cancelled.")
    if sale.returns.exists():
        raise ValueError("This sale has returns and cannot be cancelled. Return the remaining quantity instead.")
    validate_transaction_date(sale.sale_date, sale.financial_year)

    items = list(sale.items.select_related("product").all())
    for item in items:
        create_stock_transaction(
            item.product,
            StockTransaction.SALE_RETURN,
            item.quantity,
            unit_cost=item.unit_cost,
            reference=sale,
            reference_number=sale.invoice_no,
            note=f"Sale {sale.invoice_no} cancelled",
            created_by=created_by,
            transaction_date=sale.sale_date,
        )

    # Reverse any payments recorded against this sale: a cancelled document
    # must not leave a phantom receivable/credit on the customer's account.
    from accounting.integration import cancel_receipt_voucher, cancel_sale_voucher
    from customers.models import CustomerPayment

    for payment in CustomerPayment.objects.filter(
        customer=sale.customer, note=f"Payment for {sale.invoice_no}"
    ):
        cancel_receipt_voucher(payment, created_by=created_by)
        payment.delete()
    cancel_sale_voucher(sale, created_by=created_by)
    sale.status = Sale.Status.CANCELLED
    sale.paid_amount = Decimal("0")
    sale.payment_status = Sale.PaymentStatus.UNPAID
    sale.save(update_fields=["status", "paid_amount", "payment_status", "updated_at"])

    AuditLog.record(
        "SALE_CANCELLED",
        user=created_by,
        object_ref=sale.invoice_no,
        details={"items": len(items), "grand_total": str(sale.grand_total)},
    )
    original.refresh_from_db()
    return sale


@db_transaction.atomic
def create_sale_return(sale, product, quantity, reason, created_by=None):
    """Return goods from a posted sale. Server-side limits:

    - only POSTED sales can be returned
    - quantity must be positive
    - cannot return more than the remaining returnable quantity
    - the refunded amount is the returned units' pro-rata share of the
      original line total (incl. per-item discount and VAT)

    A sale whose items are all fully returned becomes RETURNED.
    """
    original = sale
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.POSTED:
        raise ValueError(f"Sale {sale.invoice_no} is {sale.get_status_display()}; returns are only allowed on posted sales.")
    validate_transaction_date(sale.sale_date, sale.financial_year)

    item = sale.items.select_related("product").filter(product=product).first()
    if not item:
        raise ValueError("Product is not part of this sale.")
    quantity = _qty(quantity)
    if quantity <= 0:
        raise ValueError("Return quantity must be greater than zero.")
    already = sum(r.quantity for r in item.return_items.all())
    remaining = item.quantity - already
    if quantity > remaining:
        raise ValueError(f"Return quantity exceeds the remaining returnable quantity ({remaining}).")

    unit_line = item.line_total / item.quantity
    unit_vat = item.vat_amount / item.quantity
    line_total = _money(quantity * unit_line)
    vat_amount = _money(quantity * unit_vat)
    net_total = _money(line_total - vat_amount)

    ret = SaleReturn.objects.create(
        return_number=next_return_number(sale.company),
        sale=sale,
        company_id=sale.company_id,
        customer=sale.customer,
        subtotal=net_total,
        discount=Decimal("0"),
        taxable_amount=net_total,
        vat_amount=vat_amount,
        grand_total=line_total,
        reason=reason,
        created_by=created_by,
    )
    SaleReturnItem.objects.create(
        sale_return=ret,
        sale_item=item,
        product=product,
        quantity=quantity,
        unit_price=item.unit_price,
        vat_rate=item.vat_rate,
        vat_amount=vat_amount,
        line_total=line_total,
    )
    create_stock_transaction(
        product,
        StockTransaction.SALE_RETURN,
        quantity,
        unit_cost=item.unit_cost,
        reference=ret,
        reference_number=ret.return_number,
        note=f"Sale return {ret.return_number}",
        created_by=created_by,
        transaction_date=ret.return_date,
    )

    from accounting.integration import post_sale_return_voucher

    post_sale_return_voucher(ret, created_by=created_by)

    fully_returned = all(
        item.quantity <= sum(r.quantity for r in item.return_items.all())
        for item in sale.items.all()
    )
    if fully_returned:
        sale.status = Sale.Status.RETURNED
        sale.save(update_fields=["status", "updated_at"])

    AuditLog.record(
        "SALE_RETURNED",
        user=created_by,
        object_ref=sale.invoice_no,
        details={"return_number": ret.return_number, "product": product.name, "quantity": str(quantity)},
    )
    original.refresh_from_db()
    return ret


def delete_sale(sale):
    """Only DRAFT sales can be deleted (they have no ledger effect yet).
    Posted/cancelled sales are financial history and must be cancelled, never deleted."""
    with db_transaction.atomic():
        sale = Sale.objects.select_for_update().get(pk=sale.pk)
        if sale.status != Sale.Status.DRAFT:
            raise ValueError("Only draft sales can be deleted. Use cancel for posted sales.")
        sale.delete()


@db_transaction.atomic
def record_sale_payment(sale, amount, payment_date, payment_method, created_by=None):
    if sale.status in (Sale.Status.DRAFT, Sale.Status.CANCELLED):
        raise ValueError("Cannot record a payment on a draft or cancelled sale.")
    validate_transaction_date(payment_date, sale.financial_year)
    if amount > sale.due_amount:
        raise ValueError(f"Payment exceeds the due amount ({sale.due_amount}).")
    from customers.models import CustomerPayment

    payment = CustomerPayment.objects.create(
        customer=sale.customer,
        amount=amount,
        payment_date=payment_date,
        payment_method=payment_method,
        note=f"Payment for {sale.invoice_no}",
        created_by=created_by,
    )
    from accounting.integration import post_receipt_voucher

    post_receipt_voucher(payment, created_by=created_by)
    sale.paid_amount += amount
    sale.save(update_fields=["paid_amount", "updated_at"])
    sale.refresh_payment_status()
    return payment