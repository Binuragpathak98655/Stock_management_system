"""Shared bill-entry engine for purchases and sales.

Every monetary calculation in the project goes through this module so the
purchase and sales screens cannot drift apart. All values are Decimal;
JavaScript totals on the entry screen are display-only and are NEVER trusted
by the backend.

Exposed helpers:

- calculate_line()           one item line breakdown
- calculate_bill_totals()    bill-level totals from line breakdowns
- amount_to_words()          Nepali/Indian numbering words (Rs ... Paisa ...)
- indian_number_format()     "1,36,723.54" grouping
- bs_date_string()           "2083/03/21" from an AD date
- next_invoice_number()      per-company/financial-year sequential number
- item_snapshot()            transaction-time product snapshot for items
"""
import re
from decimal import ROUND_HALF_UP, Decimal

from company.nepali_calendar import ad_to_bs

MONEY = Decimal("0.01")
QTY = Decimal("0.001")
DEFAULT_VAT_RATE = Decimal("13.00")

PAYMENT_MODES = [
    ("CASH", "Cash"),
    ("BANK", "Bank Transfer"),
    ("CREDIT", "Credit"),
]


def _money(value):
    return Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP)


def _qty(value):
    return Decimal(value).quantize(QTY, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Line and bill calculations
# ---------------------------------------------------------------------------

def calculate_line(quantity, unit_price, discount_percent=0, vat_rate=0):
    """Financial breakdown of one bill line (server-side only).

    gross_amount      = quantity x unit_price
    discount_amount   = gross_amount x discount_percent / 100
    taxable_amount    = gross_amount - discount_amount
    vat_amount        = taxable_amount x vat_rate / 100
    line_total        = taxable_amount + vat_amount
    """
    quantity = _qty(quantity)
    unit_price = _money(unit_price)
    discount_percent = Decimal(discount_percent or 0)
    vat_rate = Decimal(vat_rate or 0)
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")
    if unit_price < 0:
        raise ValueError("Unit price cannot be negative.")
    if not (0 <= discount_percent <= 100):
        raise ValueError("Discount percent must be between 0 and 100.")
    if vat_rate < 0:
        raise ValueError("VAT rate cannot be negative.")

    gross = _money(quantity * unit_price)
    discount_amount = _money(gross * discount_percent / Decimal("100"))
    taxable_amount = _money(gross - discount_amount)
    vat_raw = taxable_amount * vat_rate / Decimal("100")
    vat_amount = _money(vat_raw)
    line_total = _money(taxable_amount + vat_amount)
    return {
        "gross_amount": gross,
        "discount_amount": discount_amount,
        "taxable_amount": taxable_amount,
        "vat_amount": vat_amount,
        "vat_amount_raw": vat_raw,
        "line_total": line_total,
    }


def calculate_bill_totals(item_breakdowns, extra_discount=0):
    """Bill-level totals from per-item breakdowns.

    subtotal       = sum(gross_amount)
    discount       = sum(discount_amount) + extra_discount (header flat discount)
    taxable_amount = subtotal - discount
    vat_amount     = round(sum of unrounded per-line VAT) — matches the
                     reference invoice (13% of the rounded taxable amount:
                     1,36,723.54 - 1,20,994.28 = 15,729.26)
    grand_total    = taxable_amount + vat_amount
    """
    subtotal = sum(b["gross_amount"] for b in item_breakdowns) or Decimal("0")
    item_discount = sum(b["discount_amount"] for b in item_breakdowns) or Decimal("0")
    extra_discount = _money(extra_discount or 0)
    if extra_discount < 0:
        raise ValueError("Discount cannot be negative.")
    discount = _money(item_discount + extra_discount)
    taxable = _money(subtotal - discount)
    if taxable < 0:
        raise ValueError("Discount exceeds the bill amount.")
    vat = sum(b.get("vat_amount_raw", b["vat_amount"]) for b in item_breakdowns) or Decimal("0")
    grand_total = _money(taxable + _money(vat))
    return {
        "subtotal": _money(subtotal),
        "discount": discount,
        "taxable_amount": taxable,
        "vat_amount": _money(vat),
        "grand_total": grand_total,
    }


# ---------------------------------------------------------------------------
# Amount in words (Nepal / Indian numbering: Thousand, Lakh, Crore)
# ---------------------------------------------------------------------------

_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two_digits(n):
    n = int(n)
    if n < 20:
        return _ONES[n]
    return f"{_TENS[n // 10]} {_ONES[n % 10]}".strip()


def _three_digits(n):
    n = int(n)
    parts = []
    if n >= 100:
        parts.append(f"{_ONES[n // 100]} Hundred")
        n %= 100
    if n:
        parts.append(_two_digits(n))
    return " ".join(parts)


def amount_to_words(amount):
    """Convert a money amount to Nepali/Indian numbering words.

    Examples:
        136723.54 -> "Rupees One Lakh Thirty Six Thousand Seven Hundred
                      Twenty Three and Paisa Fifty Four Only"
        5000.00   -> "Rupees Five Thousand Only"
    """
    amount = Decimal(amount or 0)
    rupees = int(amount)
    paisa = int(round((amount - rupees) * 100))

    parts = []
    crore = rupees // 10000000
    rupees %= 10000000
    lakh = rupees // 100000
    rupees %= 100000
    thousand = rupees // 1000
    rupees %= 1000

    if crore:
        parts.append(f"{_three_digits(crore)} Crore")
    if lakh:
        parts.append(f"{_three_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{_three_digits(thousand)} Thousand")
    if rupees:
        parts.append(_three_digits(rupees))

    text = " ".join(parts) if parts else "Zero"
    words = f"Rupees {text}"
    if paisa:
        words += f" and Paisa {_two_digits(paisa)}"
    words += " Only"
    return words


def indian_number_format(value):
    """Format a Decimal with Indian/Nepali digit grouping: 1,36,723.54."""
    value = Decimal(value or 0)
    sign = "-" if value < 0 else ""
    value = abs(value)
    rupees, paisa = divmod(value, Decimal("1"))
    rupees = int(rupees)
    paisa = int(round(paisa * 100))
    if rupees < 1000:
        whole = str(rupees)
    else:
        whole = f"{rupees % 1000:03d}"
        rupees //= 1000
        while rupees:
            whole = f"{rupees % 100:02d},{whole}" if rupees >= 100 else f"{rupees},{whole}"
            rupees //= 100
    return f"{sign}{whole}.{paisa:02d}"


# ---------------------------------------------------------------------------
# BS date helpers
# ---------------------------------------------------------------------------

def bs_date_string(ad_date):
    """'2083/03/21' from an AD date (uses company.nepali_calendar)."""
    if not ad_date:
        return ""
    year, month, day = ad_to_bs(ad_date)
    return f"{year:04d}/{month:02d}/{day:02d}"


def apply_bs_date_fallback(post, date_field, bs_field):
    """Server-side BS -> AD fallback for the bill-entry screens.

    The visible BS date input is submitted as <bs_field>; the hidden AD input
    (<date_field>) is filled by JS conversion, which can race a fast submit.
    If the AD value is missing but a BS date was posted, convert it here so a
    quick submit cannot fail with "date is required". Returns the (possibly
    copied) QueryDict; never mutates the original.
    """
    if post.get(date_field):
        return post
    bs = post.get(bs_field, "").strip()
    if not bs:
        return post
    from company.nepali_calendar import bs_to_ad, parse_bs_date

    try:
        year, month, day = parse_bs_date(bs)
        ad = bs_to_ad(year, month, day)
    except (ValueError, TypeError):
        return post
    data = post.copy()
    data[date_field] = ad.isoformat()
    return data


# ---------------------------------------------------------------------------
# Invoice numbering (per company + financial year)
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(r"(\d+)$")

DEFAULT_DOCUMENT_PREFIXES = {
    "SALE": "SAL-",
    "PURCHASE": "PUR-",
    "SALES_RETURN": "RTN-",
    "PURCHASE_RETURN": "PRN-",
    "RECEIPT": "RCPT-",
    "PAYMENT": "PAYM-",
    "CONTRA": "CTR-",
    "JOURNAL": "JRN-",
    "STOCK_TRANSFER": "TRF-",
    "STOCK_ADJUSTMENT": "ADJ-",
    "CUSTOMER": "CUS-",
    "SUPPLIER": "SUP-",
    "EXPENSE": "EXP-",
    "INCOME": "INC-",
}


def next_document_number(
    company,
    document_type,
    financial_year=None,
    prefix=None,
    digits=4,
    seed_model=None,
    seed_field="invoice_no",
):
    """Concurrency-safe sequential number for any business document.

    - company is None (legacy/bootstrap mode): falls back to scanning the
      latest existing number so numbering stays continuous (no locking).
    - Normal mode: locks the company+year+type DocumentSequence row with
      select_for_update() and increments it inside transaction.atomic(), so
      concurrent requests cannot collide.
    - First use of a document type in a company/year: the sequence is seeded
      from the highest existing number in `seed_model` (when provided), so
      numbering continues seamlessly for pre-existing data.
    - `prefix` may be passed on every call (e.g. a company-customised invoice
      prefix); it is stored on the sequence so later calls stay consistent.
    """
    from django.db import transaction

    from .models import DocumentSequence

    if company is None:
        last_number = None
        if seed_model is not None:
            last_number = seed_model._default_manager.order_by("-id").values_list(seed_field, flat=True).first()
        if last_number:
            match = _NUM_RE.search(str(last_number))
            if match:
                return f"{prefix or ''}{int(match.group(1)) + 1:0{digits}d}"
        return f"{prefix or ''}0001"

    with transaction.atomic():
        seq = (
            DocumentSequence.objects.select_for_update(of=("self",))
            .filter(company=company, financial_year=financial_year, document_type=document_type)
            .first()
        )
        if seq is None:
            start = 1
            if seed_model is not None:
                qs = seed_model._default_manager.filter(company=company)
                if financial_year is not None:
                    qs = qs.filter(financial_year=financial_year)
                last_number = qs.order_by("-id").values_list(seed_field, flat=True).first()
                if last_number:
                    match = _NUM_RE.search(str(last_number))
                    if match:
                        start = int(match.group(1)) + 1
            seq = DocumentSequence.objects.create(
                company=company,
                financial_year=financial_year,
                document_type=document_type,
                prefix=prefix or DEFAULT_DOCUMENT_PREFIXES.get(document_type, ""),
                digits=digits,
                next_number=start,
            )
        if prefix is not None:
            seq.prefix = prefix
        number = seq.next_number
        seq.next_number += 1
        seq.save(update_fields=["prefix", "next_number", "updated_at"])
        return f"{seq.prefix}{number:0{seq.digits}d}"


def next_invoice_number(model, company=None, financial_year=None, prefix=""):
    """Sequential invoice number scoped to company + financial year.

    Falls back to scanning every row when no scope is active (legacy mode),
    so numbering stays continuous for existing data. The numeric suffix is
    parsed from the last number, so prefixes are fully configurable.
    """
    qs = model._default_manager.all()
    if company is not None:
        qs = qs.filter(company=company)
    if financial_year is not None:
        qs = qs.filter(financial_year=financial_year)
    last = qs.order_by("-id").values_list("invoice_no", flat=True).first()
    if last:
        match = _NUM_RE.search(str(last))
        if match:
            return f"{prefix}{int(match.group(1)) + 1:04d}"
    if not last:
        return f"{prefix}0001"
    return f"{prefix}0001"


# ---------------------------------------------------------------------------
# Transaction-time product snapshot
# ---------------------------------------------------------------------------

def item_snapshot(product, raw=None):
    """Snapshot product data onto a bill line so historical invoices never
    depend on current Product values.

    raw: dict submitted from the entry screen (values override product).
    """
    raw = raw or {}
    unit_name = ""
    if product.unit_id:
        unit_name = product.unit.short_name or product.unit.name
    package_unit_name = ""
    if product.package_unit_id:
        package_unit_name = product.package_unit.short_name or product.package_unit.name
    return {
        "hs_code": (raw.get("hs_code") or product.hs_code or "").strip(),
        "description": (raw.get("description") or product.description or product.name).strip(),
        "unit": (raw.get("unit") or unit_name or "").strip(),
        "package_quantity": _qty(raw.get("package_quantity") if raw.get("package_quantity") not in (None, "") else 0),
        "package_unit": (raw.get("package_unit") or package_unit_name or "").strip(),
    }