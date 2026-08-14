from django.contrib.contenttypes.models import ContentType
from django.db import transaction as db_transaction
from django.db.models import Sum

from .models import StockTransaction


def create_stock_transaction(product, transaction_type, quantity, unit_cost=0, reference=None, note="", created_by=None, commit=True):
    """Create a single stock ledger entry. `quantity` is always a positive number;
    the transaction type decides whether it increases or decreases stock."""
    from decimal import Decimal

    quantity = Decimal(quantity)
    if quantity <= 0:
        raise ValueError("Quantity must be positive.")

    entry = StockTransaction(
        product=product,
        transaction_type=transaction_type,
        quantity=quantity,
        unit_cost=unit_cost,
        note=note,
        created_by=created_by,
    )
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


def purchase_stock(product, quantity, unit_cost=0, purchase=None, created_by=None):
    return create_stock_transaction(
        product,
        StockTransaction.PURCHASE,
        quantity,
        unit_cost,
        reference=purchase,
        note=f"Purchase {purchase.invoice_no if purchase else ''}",
        created_by=created_by,
    )


def sale_stock(product, quantity, unit_cost=0, sale=None, created_by=None):
    return create_stock_transaction(
        product,
        StockTransaction.SALE,
        quantity,
        unit_cost,
        reference=sale,
        note=f"Sale {sale.invoice_no if sale else ''}",
        created_by=created_by,
    )


def purchase_return_stock(product, quantity, purchase_return=None, created_by=None):
    return create_stock_transaction(
        product,
        StockTransaction.PURCHASE_RETURN,
        quantity,
        0,
        reference=purchase_return,
        note="Purchase return",
        created_by=created_by,
    )


def sale_return_stock(product, quantity, sale_return=None, created_by=None):
    return create_stock_transaction(
        product,
        StockTransaction.SALE_RETURN,
        quantity,
        0,
        reference=sale_return,
        note="Sale return",
        created_by=created_by,
    )


@db_transaction.atomic
def process_purchase(purchase, items, created_by=None):
    """items: list of (product, quantity, unit_cost). Creates header + items + stock entries atomically."""
    from decimal import Decimal

    from purchases.models import PurchaseItem

    subtotal = Decimal("0")
    for product, qty, unit_cost in items:
        qty = Decimal(qty)
        unit_cost = Decimal(unit_cost)
        PurchaseItem.objects.create(
            purchase=purchase, product=product, quantity=qty, unit_price=unit_cost, line_total=qty * unit_cost
        )
        subtotal += qty * unit_cost
        purchase_stock(product, qty, unit_cost, purchase=purchase, created_by=created_by)

    purchase.subtotal = subtotal
    discount = purchase.discount or Decimal("0")
    tax_amount = (subtotal - discount) * (purchase.tax_rate / Decimal("100"))
    purchase.tax = tax_amount
    purchase.grand_total = subtotal - discount + tax_amount
    purchase.save(update_fields=["subtotal", "tax", "grand_total"])
    return purchase


def process_sale(sale, items, created_by=None):
    """items: list of (product, quantity, selling_price). Deducts stock, rejects if insufficient."""
    from decimal import Decimal

    from sales.models import SaleItem

    subtotal = Decimal("0")
    for product, qty, selling_price in items:
        qty = Decimal(qty)
        selling_price = Decimal(selling_price)
        if qty > StockTransaction.stock_for(product):
            raise ValueError(f"Insufficient stock for {product.name} (available: {StockTransaction.stock_for(product)}).")
        SaleItem.objects.create(
            sale=sale,
            product=product,
            quantity=qty,
            unit_price=selling_price,
            unit_cost=product.purchase_price,
            line_total=qty * selling_price,
        )
        subtotal += qty * selling_price
        sale_stock(product, qty, product.purchase_price, sale=sale, created_by=created_by)

    sale.subtotal = subtotal
    discount = sale.discount or Decimal("0")
    tax_amount = (subtotal - discount) * (sale.tax_rate / Decimal("100"))
    sale.tax = tax_amount
    sale.grand_total = subtotal - discount + tax_amount
    sale.save(update_fields=["subtotal", "tax", "grand_total"])
    return sale


def product_stock(product):
    return StockTransaction.stock_for(product)


def stock_valuation():
    from decimal import Decimal

    from django.db.models import F

    from products.models import Product

    products = Product.objects.filter(is_active=True)
    value = Decimal("0")
    cost = Decimal("0")
    for p in products:
        stock = product_stock(p)
        value += stock * p.purchase_price
        cost += stock * p.purchase_price
    return value


def total_stock_value():
    return stock_valuation()