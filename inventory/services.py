from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import transaction as db_transaction
from django.db.models import Case, DecimalField, F, Sum, When

from .models import StockTransaction

# Sign convention: quantities are stored as POSITIVE magnitudes.
# The transaction type decides the effect on stock:
#   POSITIVE_TYPES (+): OPENING, PURCHASE, SALE_RETURN, ADJUSTMENT_IN
#   NEGATIVE_TYPES (-): SALE, PURCHASE_RETURN, ADJUSTMENT_OUT, DAMAGE
#   TRANSFER_IN / TRANSFER_OUT are neutral at product level (audit only).
# current_stock = SUM(signed_quantity) over all transactions of a product.


class InsufficientStockError(ValueError):
    """Raised when a sale would exceed the available stock of a product."""


def validate_stock_availability(product, quantity):
    """Check that `quantity` can be sold from the current stock.

    Raises InsufficientStockError if not. Used by post_sale() inside an
    atomic block with product rows locked (select_for_update) so concurrent
    posts cannot both pass the check.
    """
    from decimal import Decimal

    quantity = Decimal(quantity)
    available = StockTransaction.stock_for(product)
    if quantity > available:
        raise InsufficientStockError(
            f"Insufficient stock for {product.name} (available: {available}, required: {quantity})."
        )


def create_stock_transaction(product, transaction_type, quantity, unit_cost=0, reference=None, reference_number="", note="", created_by=None, commit=True, transaction_date=None):
    """Create a single stock ledger entry. `quantity` is always a positive number;
    the transaction type decides whether it increases or decreases stock.

    `transaction_date` is the business date of the source document (invoice
    date). When omitted the ledger entry is dated with today's date.
    """
    from decimal import Decimal

    quantity = Decimal(quantity)
    if quantity <= 0:
        raise ValueError("Quantity must be positive.")

    entry = StockTransaction(
        product=product,
        company_id=product.company_id,
        transaction_type=transaction_type,
        quantity=quantity,
        unit_cost=unit_cost,
        reference_number=reference_number,
        note=note,
        created_by=created_by,
    )
    if transaction_date is not None:
        entry.transaction_date = transaction_date
    if reference is not None:
        ct = ContentType.objects.get_for_model(reference)
        entry.reference_type = ct
        entry.reference_id = reference.pk
    if commit:
        entry.save()
    return entry


def create_opening_stock(product, quantity, unit_cost=0, created_by=None):
    return create_stock_transaction(
        product, StockTransaction.OPENING, quantity, unit_cost, note="Opening stock", created_by=created_by
    )


def product_stock(product):
    return StockTransaction.stock_for(product)


def get_current_stock(product):
    """Current stock of a single product = SUM of signed ledger quantities."""
    return StockTransaction.stock_for(product)


def get_stock_value(product):
    """Basic valuation: current quantity x current purchase cost.
    Not FIFO/weighted-average accounting — a simple cost-based valuation."""
    return get_current_stock(product) * product.purchase_price


def get_stock_ledger(product):
    """Full ledger of a product, oldest first, with a correct running balance."""
    entries = StockTransaction.objects.filter(product=product).order_by("transaction_date", "id")
    running = Decimal("0")
    rows = []
    for entry in entries:
        running += entry.signed_quantity
        rows.append({"entry": entry, "balance": running})
    return rows


def get_current_stock_by_product():
    """Map {product_id: current_stock} for all products via a single aggregation query."""
    rows = (
        StockTransaction.objects.values("product_id")
        .annotate(
            total=Sum(
                Case(
                    When(transaction_type__in=StockTransaction.POSITIVE_TYPES, then="quantity"),
                    When(transaction_type__in=StockTransaction.NEGATIVE_TYPES, then=-F("quantity")),
                    default=0,
                    output_field=DecimalField(max_digits=14, decimal_places=3),
                )
            )
        )
        .values_list("product_id", "total")
    )
    return {pid: total or Decimal("0") for pid, total in rows}


def get_total_stock_value():
    """Total value of current stock across all active products (at purchase cost)."""
    from products.models import Product

    stock_map = get_current_stock_by_product()
    value = Decimal("0")
    for product in Product.objects.filter(is_active=True).only("id", "purchase_price"):
        value += stock_map.get(product.id, Decimal("0")) * product.purchase_price
    return value


def stock_valuation():
    return get_total_stock_value()


def total_stock_value():
    return get_total_stock_value()