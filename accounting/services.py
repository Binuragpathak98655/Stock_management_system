"""Double-entry voucher engine.

Every posting goes through this module — views never create financial
ledger entries directly. Invariants enforced here:

- A POSTED voucher must balance (total debit == total credit).
- Posting validates the financial year (date inside FY, FY not closed).
- All mutations run inside transaction.atomic(); the voucher row is locked
  with select_for_update() so concurrent postings cannot double-post.
- Cancellation is status-based: the cancelled voucher keeps its rows for
  audit, but only POSTED vouchers contribute to balances.
"""
from decimal import Decimal
from functools import lru_cache

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from accounts.models import AuditLog
from company.services import validate_transaction_date

MONEY = Decimal("0.01")


def _money(value):
    return Decimal(value or 0).quantize(MONEY)


# ---------------------------------------------------------------------------
# Chart of accounts
# ---------------------------------------------------------------------------

CHART_ACCOUNTS = [
    # (code, name, group_name, parent_group_name, group_type, flags)
    ("1001", "Cash", "Current Assets", "Assets", "ASSET", {"is_cash": True}),
    ("1002", "Bank", "Current Assets", "Assets", "ASSET", {"is_bank": True}),
    ("1004", "Inventory", "Current Assets", "Assets", "ASSET", {"is_inventory": True}),
    ("1005", "VAT Input", "Current Assets", "Assets", "ASSET", {}),
    ("1100", "Fixed Assets", "Fixed Assets", "Assets", "ASSET", {}),
    ("2002", "VAT Output", "Current Liabilities", "Liabilities", "LIABILITY", {}),
    ("2003", "VAT Payable", "Current Liabilities", "Liabilities", "LIABILITY", {}),
    ("2100", "Loans", "Long Term Liabilities", "Liabilities", "LIABILITY", {}),
    ("3001", "Capital", "Equity", "Equity", "EQUITY", {}),
    ("3002", "Retained Earnings", "Equity", "Equity", "EQUITY", {}),
    ("3003", "Current Year Profit", "Equity", "Equity", "EQUITY", {}),
    ("4001", "Sales", "Income", "Income", "INCOME", {}),
    ("4002", "Sales Return", "Income", "Income", "INCOME", {}),
    ("4003", "Other Income", "Income", "Income", "INCOME", {}),
    ("5001", "Cost of Goods Sold", "Expenses", "Expenses", "EXPENSE", {}),
    ("5002", "Purchase Return", "Expenses", "Expenses", "EXPENSE", {}),
    ("5003", "Rent", "Expenses", "Expenses", "EXPENSE", {}),
    ("5004", "Salary", "Expenses", "Expenses", "EXPENSE", {}),
    ("5005", "Electricity", "Expenses", "Expenses", "EXPENSE", {}),
    ("5006", "Transportation", "Expenses", "Expenses", "EXPENSE", {}),
    ("5007", "General Expenses", "Expenses", "Expenses", "EXPENSE", {}),
]


@lru_cache(maxsize=32)
def _group_keys(company_id):
    from .models import AccountGroup

    return {g.name: g.pk for g in AccountGroup.objects.filter(company_id=company_id)}


def ensure_chart_of_accounts(company):
    """Idempotently create the standard chart of accounts for a company."""
    if company is None:
        return
    from .models import AccountGroup, LedgerAccount

    _group_keys.cache_clear()
    groups = {}
    for group_type, parent_name, name in (
        ("ASSET", None, "Assets"),
        ("LIABILITY", None, "Liabilities"),
        ("EQUITY", None, "Equity"),
        ("INCOME", None, "Income"),
        ("EXPENSE", None, "Expenses"),
        ("ASSET", "Assets", "Current Assets"),
        ("ASSET", "Assets", "Fixed Assets"),
        ("ASSET", "Current Assets", "Sundry Debtors"),
        ("LIABILITY", "Liabilities", "Current Liabilities"),
        ("LIABILITY", "Liabilities", "Long Term Liabilities"),
        ("LIABILITY", "Current Liabilities", "Sundry Creditors"),
    ):
        parent = groups.get(parent_name)
        groups[name], _ = AccountGroup.objects.get_or_create(
            company=company,
            parent=parent,
            name=name,
            defaults={"group_type": group_type, "is_system": True},
        )
    for code, name, group_name, _parent, group_type, flags in CHART_ACCOUNTS:
        ledger, _ = LedgerAccount.objects.get_or_create(
            company=company,
            code=code,
            defaults={
                "name": name,
                "group": groups[group_name],
                "is_system": True,
                **flags,
            },
        )
        if ledger.group_id != groups[group_name].pk:
            ledger.group = groups[group_name]
            ledger.save(update_fields=["group", "updated_at"])
    return True


def get_chart_ledger(company, code, name=None):
    """Fetch a standard chart ledger by code (creating the chart lazily)."""
    from .models import LedgerAccount

    ensure_chart_of_accounts(company)
    return LedgerAccount.objects.filter(company=company, code=code).first()


def get_cash_ledger(company):
    return get_chart_ledger(company, "1001", "Cash")


def get_bank_ledger(company):
    return get_chart_ledger(company, "1002", "Bank")


def get_inventory_ledger(company):
    return get_chart_ledger(company, "1004", "Inventory")


def get_vat_input_ledger(company):
    return get_chart_ledger(company, "1005", "VAT Input")


def get_vat_output_ledger(company):
    return get_chart_ledger(company, "2002", "VAT Output")


def get_vat_payable_ledger(company):
    return get_chart_ledger(company, "2003", "VAT Payable")


def get_sales_ledger(company):
    return get_chart_ledger(company, "4001", "Sales")


def get_sales_return_ledger(company):
    return get_chart_ledger(company, "4002", "Sales Return")


def get_other_income_ledger(company):
    return get_chart_ledger(company, "4003", "Other Income")


def get_cogs_ledger(company):
    return get_chart_ledger(company, "5001", "Cost of Goods Sold")


def get_purchase_return_ledger(company):
    return get_chart_ledger(company, "5002", "Purchase Return")


def get_expense_ledger(company, code="5007", name="General Expenses"):
    from .models import LedgerAccount

    ensure_chart_of_accounts(company)
    ledger = LedgerAccount.objects.filter(company=company, code=code).first()
    if ledger is None:
        group = company.account_groups.filter(name="Expenses").first()
        ledger = LedgerAccount.objects.create(
            company=company, group=group, code=code, name=name, is_system=True
        )
    return ledger


def get_customer_ledger(customer):
    """The LedgerAccount behind a Customer (created lazily under the Sundry
    Debtors group). Customer balances derive from this ledger."""
    from .models import LedgerAccount

    if customer.accounting_ledger_id:
        return customer.accounting_ledger
    ensure_chart_of_accounts(customer.company)
    debtors = customer.company.account_groups.filter(name="Sundry Debtors").first()
    ledger, _ = LedgerAccount.objects.get_or_create(
        company=customer.company,
        name=customer.name,
        defaults={
            "group": debtors,
            "code": customer.customer_code or f"CUS-{customer.pk:04d}",
            "is_customer_ledger": True,
            "is_system": True,
        },
    )
    if ledger.code != (customer.customer_code or f"CUS-{customer.pk:04d}"):
        ledger.code = customer.customer_code or f"CUS-{customer.pk:04d}"
        ledger.save(update_fields=["code", "updated_at"])
    Customer_ = customer.__class__
    Customer_.objects.filter(pk=customer.pk).update(accounting_ledger=ledger)
    return ledger


def get_supplier_ledger(supplier):
    """The LedgerAccount behind a Supplier (created lazily under the Sundry
    Creditors group). Supplier balances derive from this ledger."""
    from .models import LedgerAccount

    if supplier.accounting_ledger_id:
        return supplier.accounting_ledger
    ensure_chart_of_accounts(supplier.company)
    creditors = supplier.company.account_groups.filter(name="Sundry Creditors").first()
    ledger, _ = LedgerAccount.objects.get_or_create(
        company=supplier.company,
        name=supplier.name,
        defaults={
            "group": creditors,
            "code": supplier.supplier_code or f"SUP-{supplier.pk:04d}",
            "is_supplier_ledger": True,
            "is_system": True,
        },
    )
    if ledger.code != (supplier.supplier_code or f"SUP-{supplier.pk:04d}"):
        ledger.code = supplier.supplier_code or f"SUP-{supplier.pk:04d}"
        ledger.save(update_fields=["code", "updated_at"])
    Supplier_ = supplier.__class__
    Supplier_.objects.filter(pk=supplier.pk).update(accounting_ledger=ledger)
    return ledger


# ---------------------------------------------------------------------------
# Voucher creation / posting
# ---------------------------------------------------------------------------

def next_voucher_number(company, financial_year, voucher_type):
    from billing.models import DocumentSequence
    from billing.services import next_document_number

    return next_document_number(
        company,
        voucher_type,
        financial_year=financial_year,
        seed_model=None,
    )


def create_voucher(company, financial_year, voucher_type, voucher_date, narration="", reference_number="", created_by=None, entries=()):
    """Create a DRAFT voucher with optional entries.

    entries: iterable of dicts {ledger_account, debit, credit, narration, reference}.
    A draft may be unbalanced; post_voucher() refuses to post it.
    """
    from .models import Voucher

    with transaction.atomic():
        voucher = Voucher.objects.create(
            company=company,
            financial_year=financial_year,
            voucher_number=next_voucher_number(company, financial_year, voucher_type),
            voucher_type=voucher_type,
            voucher_date=voucher_date,
            narration=narration,
            reference_number=reference_number,
            status=Voucher.DRAFT,
            created_by=created_by,
        )
        for raw in entries:
            add_voucher_entry(voucher, raw["ledger_account"], raw.get("debit", 0), raw.get("credit", 0), raw.get("narration", ""), raw.get("reference", ""))
        return voucher


def add_voucher_entry(voucher, ledger_account, debit=0, credit=0, narration="", reference=""):
    from .models import Voucher, VoucherEntry

    debit = _money(debit)
    credit = _money(credit)
    if debit < 0 or credit < 0:
        raise ValueError("Debit/credit amounts cannot be negative.")
    if debit and credit:
        raise ValueError("A voucher entry cannot contain both debit and credit.")
    if not debit and not credit:
        raise ValueError("A voucher entry must have a debit or credit amount.")
    if voucher.status != Voucher.DRAFT:
        raise ValueError("Entries can only be added to draft vouchers.")
    return VoucherEntry.objects.create(
        voucher=voucher,
        ledger_account=ledger_account,
        debit=debit,
        credit=credit,
        narration=narration,
        reference=reference,
    )


def validate_voucher(voucher):
    """Raise ValueError unless the voucher entries balance."""
    from django.db.models import Sum

    totals = voucher.entries.aggregate(d=Sum("debit"), c=Sum("credit"))
    debit_total = totals["d"] or Decimal("0")
    credit_total = totals["c"] or Decimal("0")
    if debit_total != credit_total:
        raise ValueError(
            f"Unbalanced voucher: debit {debit_total} != credit {credit_total}."
        )
    return debit_total


def post_voucher(voucher, created_by=None, validate_financial_year=True):
    """Post a draft voucher. Locks the row, re-validates balance and the
    financial year, then marks it POSTED."""
    from .models import Voucher

    with transaction.atomic():
        voucher = Voucher.objects.select_for_update(of=("self",)).get(pk=voucher.pk)
        if voucher.status != Voucher.DRAFT:
            raise ValueError(f"Voucher {voucher.voucher_number} is {voucher.get_status_display()}; only drafts can be posted.")
        validate_voucher(voucher)
        if validate_financial_year:
            validate_transaction_date(voucher.voucher_date, voucher.financial_year)
        voucher.status = Voucher.POSTED
        voucher.posted_at = timezone.now()
        voucher.created_by = created_by or voucher.created_by
        voucher.save(update_fields=["status", "posted_at", "created_by", "updated_at"])
        AuditLog.record(
            "VOUCHER_POSTED",
            user=created_by,
            company=voucher.company,
            object_ref=voucher.voucher_number,
            details={"type": voucher.voucher_type, "date": voucher.voucher_date.isoformat()},
        )
        return voucher


def cancel_voucher(voucher, created_by=None):
    """Cancel a posted voucher. Its rows remain for audit, but balances only
    include POSTED vouchers, so the financial effect is reversed."""
    from .models import Voucher

    with transaction.atomic():
        voucher = Voucher.objects.select_for_update(of=("self",)).get(pk=voucher.pk)
        if voucher.status != Voucher.POSTED:
            raise ValueError(f"Voucher {voucher.voucher_number} is {voucher.get_status_display()}; only posted vouchers can be cancelled.")
        voucher.status = Voucher.CANCELLED
        voucher.cancelled_at = timezone.now()
        voucher.save(update_fields=["status", "cancelled_at", "updated_at"])
        AuditLog.record(
            "VOUCHER_CANCELLED",
            user=created_by,
            company=voucher.company,
            object_ref=voucher.voucher_number,
            details={"type": voucher.voucher_type},
        )
        return voucher


def reverse_voucher(voucher, created_by=None, narration=""):
    """Create a new POSTED reversal voucher with the sides swapped.

    The original voucher stays POSTED (or is cancelled by the caller); the
    reversal gives an explicit paper trail for corrections/refunds.
    """
    from .models import Voucher

    if voucher.status != Voucher.POSTED:
        raise ValueError("Only posted vouchers can be reversed.")
    entries = [
        {"ledger_account": e.ledger_account, "credit": e.debit, "debit": e.credit, "narration": e.narration}
        for e in voucher.entries.all()
    ]
    reversal = create_voucher(
        company=voucher.company,
        financial_year=voucher.financial_year,
        voucher_type=Voucher.JOURNAL,
        voucher_date=timezone.localdate(),
        narration=narration or f"Reversal of {voucher.voucher_number}",
        reference_number=voucher.voucher_number,
        created_by=created_by,
        entries=entries,
    )
    return post_voucher(reversal, created_by=created_by)


# ---------------------------------------------------------------------------
# Balances / trial balance
# ---------------------------------------------------------------------------

def ledger_totals(ledger, up_to_date=None):
    """(debit, credit) totals of POSTED entries for a ledger.

    up_to_date: optional date; entries after it are excluded.
    """
    from django.db.models import Q

    from .models import Voucher, VoucherEntry

    qs = VoucherEntry.objects.filter(ledger_account=ledger, voucher__status=Voucher.POSTED)
    if up_to_date is not None:
        qs = qs.filter(voucher__voucher_date__lte=up_to_date)
    totals = qs.aggregate(d=Sum("debit"), c=Sum("credit"))
    return (totals["d"] or Decimal("0"), totals["c"] or Decimal("0"))


def get_ledger_balance(ledger, up_to_date=None):
    """Signed balance of a ledger (positive = debit-normal).

    Returns a dict: {debit, credit, opening, opening_type, balance, balance_type}
    """
    debit, credit = ledger_totals(ledger, up_to_date)
    opening = _money(ledger.opening_balance)
    if ledger.opening_balance_type == ledger.CR:
        opening = -opening
    net = opening + debit - credit
    balance_type = ledger.DR if net >= 0 else ledger.CR
    return {
        "debit": debit,
        "credit": credit,
        "opening": opening,
        "opening_type": ledger.opening_balance_type,
        "balance": abs(net),
        "balance_type": balance_type,
        "net": net,
    }


def get_trial_balance(company, financial_year=None, up_to_date=None):
    """Per-ledger DR/CR totals (opening + posted entries) for the company.

    Returns (rows, debit_total, credit_total); the totals must be equal when
    the books balance.
    """
    from django.db.models import Q

    from .models import LedgerAccount, Voucher, VoucherEntry

    ledgers = LedgerAccount.objects.filter(company=company, is_active=True).select_related("group")
    rows = []
    debit_total = Decimal("0")
    credit_total = Decimal("0")
    for ledger in ledgers:
        balance = get_ledger_balance(ledger, up_to_date)
        dr, cr = Decimal("0"), Decimal("0")
        if balance["balance_type"] == ledger.DR:
            dr = balance["balance"]
        else:
            cr = balance["balance"]
        rows.append({"ledger": ledger, "debit": dr, "credit": cr, "balance": balance})
        debit_total += dr
        credit_total += cr
    return rows, _money(debit_total), _money(credit_total)


def _group_ledgers(company, group_name):
    from .models import LedgerAccount

    group = company.account_groups.filter(name=group_name).first()
    if group is None:
        return LedgerAccount.objects.none()
    return LedgerAccount.objects.filter(company=company, group=group)


def get_receivables_total(company, up_to_date=None):
    """Total customer outstanding (sum of Sundry Debtors ledgers)."""
    from decimal import Decimal as D

    total = D("0")
    for ledger in _group_ledgers(company, "Sundry Debtors"):
        total += get_ledger_balance(ledger, up_to_date)["net"]
    return total if total > 0 else D("0")


def get_payables_total(company, up_to_date=None):
    """Total supplier outstanding (sum of Sundry Creditors ledgers)."""
    from decimal import Decimal as D

    total = D("0")
    for ledger in _group_ledgers(company, "Sundry Creditors"):
        net = get_ledger_balance(ledger, up_to_date)["net"]
        if net < 0:
            total += -net
    return total


def company_balances(company, up_to_date=None):
    """Convenience aggregates for dashboards/reports."""
    return {
        "cash": get_ledger_balance(get_cash_ledger(company), up_to_date),
        "bank": get_ledger_balance(get_bank_ledger(company), up_to_date),
        "receivables": get_receivables_total(company, up_to_date),
        "payables": get_payables_total(company, up_to_date),
        "inventory": get_ledger_balance(get_inventory_ledger(company), up_to_date),
        "vat_input": get_ledger_balance(get_vat_input_ledger(company), up_to_date),
        "vat_output": get_ledger_balance(get_vat_output_ledger(company), up_to_date),
    }