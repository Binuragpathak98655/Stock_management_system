"""Accounting integration for business documents.

Bridge between the operational apps (sales, purchases, payments) and the
double-entry engine (accounting.services). Each posted document creates a
POSTED voucher inside the same transaction.atomic() block as the document
posting, so business record + stock movement + voucher either all commit
or all roll back.

Voucher layout (Nepal VAT):

  Sales:        DR Customer (full)        CR Sales / CR VAT Output
                + COGS: DR Cost of Goods Sold, CR Inventory
  Purchase:     DR Inventory / DR VAT Input        CR Supplier (full)
  Sale return:  DR Sales Return / DR VAT Output    CR Customer
                + COGS reversal: DR Inventory, CR Cost of Goods Sold
  Purchase ret: DR Supplier                        CR Purchase Return / CR VAT Input
  Receipt:      DR Cash/Bank                       CR Customer
  Payment:      DR Supplier                        CR Cash/Bank
  Expense:      DR Expense                         CR Cash/Bank

The paid/cash side of an invoice is NOT folded into the sales/purchase
voucher — it flows through separate receipt/payment vouchers so the
invoice voucher always books the full receivable/payable and the payment
service settles it. This keeps CustomerPayment and the ledger aligned.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from .models import Voucher
from .services import (
    cancel_voucher,
    create_voucher,
    ensure_chart_of_accounts,
    get_bank_ledger,
    get_cash_ledger,
    get_cogs_ledger,
    get_customer_ledger,
    get_inventory_ledger,
    get_purchase_return_ledger,
    get_sales_ledger,
    get_sales_return_ledger,
    get_supplier_ledger,
    get_vat_input_ledger,
    get_vat_output_ledger,
    post_voucher,
)

MONEY = Decimal("0.01")


def _money(value):
    return Decimal(value or 0).quantize(MONEY, rounding=ROUND_HALF_UP)


def _cash_bank_ledger(company, payment_method):
    if payment_method in ("BANK", "CHEQUE", "CARD", "MOBILE"):
        return get_bank_ledger(company)
    return get_cash_ledger(company)


def _find_voucher(company, voucher_type, reference_number, status=None):
    qs = Voucher.objects.filter(company=company, voucher_type=voucher_type, reference_number=reference_number)
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("id").first()


# ---------------------------------------------------------------------------
# Sales
# ---------------------------------------------------------------------------

def post_sale_voucher(sale, created_by=None):
    """POSTED SALES voucher for a posted sale (idempotent)."""
    company = sale.company
    if company is None:
        return None
    if _find_voucher(company, Voucher.SALES, sale.invoice_no, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    entries = [
        {"ledger_account": get_customer_ledger(sale.customer), "debit": sale.grand_total, "reference": sale.invoice_no},
        {"ledger_account": get_sales_ledger(company), "credit": sale.taxable_amount, "reference": sale.invoice_no},
    ]
    if _money(sale.tax) > 0:
        entries.append({"ledger_account": get_vat_output_ledger(company), "credit": sale.tax, "reference": sale.invoice_no})
    cogs_total = _money(sum(i.quantity * i.unit_cost for i in sale.items.all()))
    if cogs_total > 0:
        entries.append({"ledger_account": get_cogs_ledger(company), "debit": cogs_total, "reference": sale.invoice_no})
        entries.append({"ledger_account": get_inventory_ledger(company), "credit": cogs_total, "reference": sale.invoice_no})
    voucher = create_voucher(
        company,
        sale.financial_year,
        Voucher.SALES,
        sale.sale_date,
        narration=f"Sale {sale.invoice_no}",
        reference_number=sale.invoice_no,
        created_by=created_by,
        entries=entries,
    )
    return post_voucher(voucher, created_by=created_by)


def cancel_sale_voucher(sale, created_by=None):
    if sale.company is None:
        return
    voucher = _find_voucher(sale.company, Voucher.SALES, sale.invoice_no)
    if voucher and voucher.status == Voucher.POSTED:
        cancel_voucher(voucher, created_by=created_by)


def post_sale_return_voucher(sale_return, created_by=None):
    """POSTED SALES_RETURN voucher (idempotent by return_number)."""
    company = sale_return.company
    if company is None:
        return None
    if _find_voucher(company, Voucher.SALES_RETURN, sale_return.return_number, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    customer_ledger = get_customer_ledger(sale_return.customer)
    entries = [
        {"ledger_account": get_sales_return_ledger(company), "debit": sale_return.taxable_amount, "reference": sale_return.return_number},
    ]
    if _money(sale_return.vat_amount) > 0:
        entries.append({"ledger_account": get_vat_output_ledger(company), "debit": sale_return.vat_amount, "reference": sale_return.return_number})
    entries.append({"ledger_account": customer_ledger, "credit": sale_return.grand_total, "reference": sale_return.return_number})
    cogs_returned = _money(sum(i.quantity * i.sale_item.unit_cost for i in sale_return.items.all()))
    if cogs_returned > 0:
        entries.append({"ledger_account": get_inventory_ledger(company), "debit": cogs_returned, "reference": sale_return.return_number})
        entries.append({"ledger_account": get_cogs_ledger(company), "credit": cogs_returned, "reference": sale_return.return_number})
    voucher = create_voucher(
        company,
        sale_return.sale.financial_year,
        Voucher.SALES_RETURN,
        sale_return.return_date,
        narration=f"Sale return {sale_return.return_number} against {sale_return.sale.invoice_no}",
        reference_number=sale_return.return_number,
        created_by=created_by,
        entries=entries,
    )
    return post_voucher(voucher, created_by=created_by)


# ---------------------------------------------------------------------------
# Purchases
# ---------------------------------------------------------------------------

def post_purchase_voucher(purchase, created_by=None):
    """POSTED PURCHASE voucher for a posted purchase (idempotent)."""
    company = purchase.company
    if company is None:
        return None
    if _find_voucher(company, Voucher.PURCHASE, purchase.invoice_no, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    entries = [
        {"ledger_account": get_inventory_ledger(company), "debit": purchase.taxable_amount, "reference": purchase.invoice_no},
    ]
    if _money(purchase.tax) > 0:
        entries.append({"ledger_account": get_vat_input_ledger(company), "debit": purchase.tax, "reference": purchase.invoice_no})
    entries.append({"ledger_account": get_supplier_ledger(purchase.supplier), "credit": purchase.grand_total, "reference": purchase.invoice_no})
    voucher = create_voucher(
        company,
        purchase.financial_year,
        Voucher.PURCHASE,
        purchase.purchase_date,
        narration=f"Purchase {purchase.invoice_no}",
        reference_number=purchase.invoice_no,
        created_by=created_by,
        entries=entries,
    )
    return post_voucher(voucher, created_by=created_by)


def cancel_purchase_voucher(purchase, created_by=None):
    if purchase.company is None:
        return
    voucher = _find_voucher(purchase.company, Voucher.PURCHASE, purchase.invoice_no)
    if voucher and voucher.status == Voucher.POSTED:
        cancel_voucher(voucher, created_by=created_by)


def post_purchase_return_voucher(purchase_return, created_by=None):
    """POSTED PURCHASE_RETURN voucher.

    Purchase returns store a single inclusive amount; the VAT part is
    recovered from the original purchase line's VAT rate.
    """
    purchase = purchase_return.purchase
    company = purchase.company
    if company is None:
        return None
    reference = f"{purchase.invoice_no}-RET-{purchase_return.pk}"
    if _find_voucher(company, Voucher.PURCHASE_RETURN, reference, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    item = purchase.items.filter(product=purchase_return.product).first()
    vat_rate = item.vat_rate if item else Decimal("0")
    amount = _money(purchase_return.amount)
    if vat_rate > 0:
        net = _money(amount * Decimal("100") / (Decimal("100") + vat_rate))
        vat = _money(amount - net)
    else:
        net, vat = amount, Decimal("0")
    entries = [
        {"ledger_account": get_supplier_ledger(purchase.supplier), "debit": amount, "reference": reference},
        {"ledger_account": get_inventory_ledger(company), "credit": net, "reference": reference},
    ]
    if vat > 0:
        entries.append({"ledger_account": get_vat_input_ledger(company), "credit": vat, "reference": reference})
    voucher = create_voucher(
        company,
        purchase.financial_year,
        Voucher.PURCHASE_RETURN,
        purchase_return.return_date,
        narration=f"Purchase return {reference}",
        reference_number=reference,
        created_by=created_by,
        entries=entries,
    )
    return post_voucher(voucher, created_by=created_by)


# ---------------------------------------------------------------------------
# Receipts / payments / expenses
# ---------------------------------------------------------------------------

def post_receipt_voucher(payment, created_by=None):
    """RECEIPT voucher for a CustomerPayment (DR Cash/Bank, CR Customer)."""
    company = payment.customer.company
    if company is None:
        return None
    reference = f"RC-{payment.pk}"
    if _find_voucher(company, Voucher.RECEIPT, reference, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    customer_ledger = get_customer_ledger(payment.customer)
    voucher = create_voucher(
        company,
        None,
        Voucher.RECEIPT,
        payment.payment_date,
        narration=f"Received {payment.amount} from {payment.customer.name}",
        reference_number=reference,
        created_by=created_by,
        entries=[
            {"ledger_account": _cash_bank_ledger(company, payment.payment_method), "debit": payment.amount, "reference": reference},
            {"ledger_account": customer_ledger, "credit": payment.amount, "reference": reference},
        ],
    )
    return post_voucher(voucher, created_by=created_by)


def post_payment_voucher(payment, created_by=None):
    """PAYMENT voucher for a SupplierPayment (DR Supplier, CR Cash/Bank)."""
    company = payment.supplier.company
    if company is None:
        return None
    reference = f"PY-{payment.pk}"
    if _find_voucher(company, Voucher.PAYMENT, reference, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    supplier_ledger = get_supplier_ledger(payment.supplier)
    voucher = create_voucher(
        company,
        None,
        Voucher.PAYMENT,
        payment.payment_date,
        narration=f"Paid {payment.amount} to {payment.supplier.name}",
        reference_number=reference,
        created_by=created_by,
        entries=[
            {"ledger_account": supplier_ledger, "debit": payment.amount, "reference": reference},
            {"ledger_account": _cash_bank_ledger(company, payment.payment_method), "credit": payment.amount, "reference": reference},
        ],
    )
    return post_voucher(voucher, created_by=created_by)


def cancel_receipt_voucher(payment, created_by=None):
    company = payment.customer.company
    if company is None:
        return
    voucher = _find_voucher(company, Voucher.RECEIPT, f"RC-{payment.pk}")
    if voucher and voucher.status == Voucher.POSTED:
        cancel_voucher(voucher, created_by=created_by)


def cancel_payment_voucher(payment, created_by=None):
    company = payment.supplier.company
    if company is None:
        return
    voucher = _find_voucher(company, Voucher.PAYMENT, f"PY-{payment.pk}")
    if voucher and voucher.status == Voucher.POSTED:
        cancel_voucher(voucher, created_by=created_by)


def post_expense_voucher(expense, created_by=None):
    """PAYMENT voucher for an Expense (DR Expense, CR Cash/Bank)."""
    company = expense.company
    if company is None:
        return None
    reference = f"EX-{expense.pk}"
    if _find_voucher(company, Voucher.PAYMENT, reference, Voucher.POSTED):
        return None
    ensure_chart_of_accounts(company)
    expense_ledger = get_expense_ledger_for_category(company, expense.category, expense.title)
    voucher = create_voucher(
        company,
        None,
        Voucher.PAYMENT,
        expense.expense_date,
        narration=f"Expense: {expense.title}",
        reference_number=reference,
        created_by=created_by,
        entries=[
            {"ledger_account": expense_ledger, "debit": expense.amount, "reference": reference},
            {"ledger_account": _cash_bank_ledger(company, expense.payment_method), "credit": expense.amount, "reference": reference},
        ],
    )
    return post_voucher(voucher, created_by=created_by)


def cancel_expense_voucher(expense, created_by=None):
    company = expense.company
    if company is None:
        return
    voucher = _find_voucher(company, Voucher.PAYMENT, f"EX-{expense.pk}")
    if voucher and voucher.status == Voucher.POSTED:
        cancel_voucher(voucher, created_by=created_by)


_EXPENSE_CODES = {
    "RENT": ("5003", "Rent"),
    "SALARY": ("5004", "Salary"),
    "ELECTRICITY": ("5005", "Electricity"),
    "TRANSPORT": ("5006", "Transportation"),
}


def get_expense_ledger_for_category(company, category, fallback_name):
    from .services import get_expense_ledger

    code, name = _EXPENSE_CODES.get((category or "").upper().strip(), ("5007", fallback_name or "General Expenses"))
    return get_expense_ledger(company, code=code, name=name)