from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from inventory.models import StockTransaction
from inventory.services import (
    get_current_stock,
    get_current_stock_by_product,
    get_stock_ledger,
    get_stock_value,
    get_total_stock_value,
)
from products.models import Brand, Category, Product, Unit

User = get_user_model()


class SetupMixin:
    def setUp(self):
        self.category = Category.objects.create(name="Electronics")
        self.unit = Unit.objects.create(name="Piece", short_name="pcs")
        self.brand = Brand.objects.create(name="ACME")
        self.product = Product.objects.create(
            name="Laptop",
            sku="LAP-001",
            category=self.category,
            unit=self.unit,
            brand=self.brand,
            purchase_price=Decimal("50000"),
            selling_price=Decimal("60000"),
            min_stock=Decimal("5"),
            opening_stock=Decimal("10"),
        )
        StockTransaction.objects.create(
            product=self.product,
            transaction_type=StockTransaction.OPENING,
            quantity=Decimal("10"),
            unit_cost=Decimal("50000"),
            note="Opening",
        )


class OpeningStockCommandTests(SetupMixin, TestCase):
    def test_command_creates_opening_transactions(self):
        StockTransaction.objects.all().delete()
        Product.objects.all().delete()
        self.product = Product.objects.create(
            name="Laptop", sku="LAP-001", category=self.category, unit=self.unit, brand=self.brand,
            purchase_price=Decimal("50000"), selling_price=Decimal("60000"), opening_stock=Decimal("10"),
        )
        out = StringIO()
        call_command("create_opening_stock_transactions", stdout=out)
        self.assertEqual(StockTransaction.objects.filter(transaction_type=StockTransaction.OPENING).count(), 1)
        txn = StockTransaction.objects.get(transaction_type=StockTransaction.OPENING)
        self.assertEqual(txn.quantity, Decimal("10"))
        self.assertEqual(txn.unit_cost, Decimal("50000"))

    def test_command_is_idempotent(self):
        call_command("create_opening_stock_transactions", stdout=StringIO())
        call_command("create_opening_stock_transactions", stdout=StringIO())
        self.assertEqual(
            StockTransaction.objects.filter(product=self.product, transaction_type=StockTransaction.OPENING).count(),
            1,
        )

    def test_zero_opening_stock_not_created(self):
        Product.objects.create(
            name="Zero", sku="ZERO-1", category=self.category, unit=self.unit, brand=self.brand,
            purchase_price=Decimal("10"), selling_price=Decimal("15"), opening_stock=Decimal("0"),
        )
        call_command("create_opening_stock_transactions", stdout=StringIO())
        self.assertFalse(
            StockTransaction.objects.filter(product__sku="ZERO-1", transaction_type=StockTransaction.OPENING).exists()
        )


class StockServiceTests(SetupMixin, TestCase):
    def test_get_current_stock(self):
        self.assertEqual(get_current_stock(self.product), Decimal("10"))

    def test_get_stock_value(self):
        self.assertEqual(get_stock_value(self.product), Decimal("500000"))

    def test_get_current_stock_by_product(self):
        stock_map = get_current_stock_by_product()
        self.assertEqual(stock_map[self.product.pk], Decimal("10"))

    def test_get_total_stock_value(self):
        self.assertEqual(get_total_stock_value(), Decimal("500000"))

    def test_stock_ledger_running_balance(self):
        ledger = get_stock_ledger(self.product)
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["balance"], Decimal("10"))

    def test_low_stock_and_out_of_stock(self):
        self.assertFalse(self.product.is_low_stock)
        self.assertFalse(self.product.is_out_of_stock)
        # zero stock -> out of stock
        StockTransaction.objects.create(
            product=self.product,
            transaction_type=StockTransaction.PURCHASE_RETURN,
            quantity=Decimal("10"),
            note="reverse",
        )
        self.assertTrue(self.product.is_out_of_stock)

    def test_stock_transaction_positive_quantity_constraint(self):
        with self.assertRaises(Exception):
            StockTransaction.objects.create(
                product=self.product,
                transaction_type=StockTransaction.PURCHASE,
                quantity=Decimal("-5"),
            )

    def test_recalculate_stock_command_runs(self):
        out = StringIO()
        call_command("recalculate_stock", stdout=out)
        self.assertIn("Total stock value", out.getvalue())