from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from customers.models import Customer
from inventory.models import StockTransaction
from payments.models import Expense
from products.models import Brand, Category, Product, Unit
from purchases.models import Purchase
from purchases.services import create_purchase, create_purchase_return, record_purchase_payment
from sales.models import Sale, SaleItem
from sales.services import create_sale, create_sale_return, record_sale_payment
from suppliers.models import Supplier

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
            purchase_price=Decimal("1000"),
            selling_price=Decimal("1200"),
            min_stock=Decimal("5"),
            opening_stock=Decimal("10"),
        )
        StockTransaction.objects.create(
            product=self.product,
            transaction_type=StockTransaction.OPENING,
            quantity=Decimal("10"),
            unit_cost=Decimal("1000"),
            note="Opening",
        )
        self.supplier = Supplier.objects.create(name="Supplier A", phone="01111111111")
        self.customer = Customer.objects.create(name="Customer A", phone="02222222222")
        self.user = User.objects.create_user("tester", password="pass12345", role=User.Role.MANAGER)


class StockTransactionTests(SetupMixin, TestCase):
    def test_open_and_purchase_and_sale(self):
        """10 + 20 - 5 = 25"""
        purchase = create_purchase(
            None,
            self.supplier,
            date.today(),
            [{"product": self.product, "quantity": Decimal("20"), "unit_price": Decimal("1000")}],
            tax_rate=Decimal("5"),
        )
        self.assertEqual(self.product.current_stock, Decimal("30"))
        self.assertEqual(purchase.grand_total, Decimal("21000"))

        sale = create_sale(
            None,
            self.customer,
            date.today(),
            [{"product": self.product, "quantity": Decimal("5"), "unit_price": Decimal("1200")}],
            tax_rate=Decimal("5"),
        )
        self.assertEqual(self.product.current_stock, Decimal("25"))
        self.assertEqual(sale.grand_total, Decimal("6300"))
        self.assertEqual(SaleItem.objects.get(sale=sale, product=self.product).unit_cost, Decimal("1000"))

    def test_sale_rejects_insufficient_stock(self):
        with self.assertRaises(ValueError):
            create_sale(
                None,
                self.customer,
                date.today(),
                [{"product": self.product, "quantity": Decimal("100"), "unit_price": Decimal("1200")}],
            )
        self.assertEqual(self.product.current_stock, Decimal("10"))
        self.assertEqual(Sale.objects.count(), 0)

    def test_sale_return_restores_stock(self):
        create_sale(
            None,
            self.customer,
            date.today(),
            [{"product": self.product, "quantity": Decimal("5"), "unit_price": Decimal("1200")}],
        )
        sale = Sale.objects.get()
        create_sale_return(sale, self.product, Decimal("2"), "customer changed mind", created_by=self.user)
        self.assertEqual(self.product.current_stock, Decimal("7"))

    def test_purchase_return_decreases_stock(self):
        purchase = create_purchase(
            None,
            self.supplier,
            date.today(),
            [{"product": self.product, "quantity": Decimal("10"), "unit_price": Decimal("1000")}],
        )
        self.assertEqual(self.product.current_stock, Decimal("20"))
        create_purchase_return(purchase, self.product, Decimal("4"), "damaged goods", created_by=self.user)
        self.assertEqual(self.product.current_stock, Decimal("16"))

    def test_payment_updates_status_and_balance(self):
        purchase = create_purchase(
            None,
            self.supplier,
            date.today(),
            [{"product": self.product, "quantity": Decimal("10"), "unit_price": Decimal("1000")}],
            paid_amount=Decimal("5000"),
        )
        self.assertEqual(purchase.payment_status, Purchase.PaymentStatus.PARTIAL)
        self.assertEqual(self.supplier.outstanding_balance, Decimal("5000"))
        record_purchase_payment(purchase, Decimal("5000"), date.today(), "CASH", created_by=self.user)
        self.assertEqual(purchase.payment_status, Purchase.PaymentStatus.PAID)
        self.assertEqual(self.supplier.outstanding_balance, Decimal("0"))

    def test_sale_payment_updates_receivables(self):
        sale = create_sale(
            None,
            self.customer,
            date.today(),
            [{"product": self.product, "quantity": Decimal("5"), "unit_price": Decimal("1200")}],
            paid_amount=Decimal("3000"),
        )
        self.assertEqual(sale.payment_status, Sale.PaymentStatus.PARTIAL)
        self.assertEqual(self.customer.receivables, Decimal("3000"))
        record_sale_payment(sale, Decimal("3000"), date.today(), "CASH", created_by=self.user)
        self.assertEqual(self.customer.receivables, Decimal("0"))

    def test_delete_purchase_reverses_stock(self):
        create_purchase(
            None,
            self.supplier,
            date.today(),
            [{"product": self.product, "quantity": Decimal("10"), "unit_price": Decimal("1000")}],
        )
        self.assertEqual(self.product.current_stock, Decimal("20"))
        purchase = Purchase.objects.get()
        from purchases.services import delete_purchase
        delete_purchase(purchase)
        self.assertEqual(self.product.current_stock, Decimal("10"))

    def test_delete_sale_restores_stock(self):
        create_sale(
            None,
            self.customer,
            date.today(),
            [{"product": self.product, "quantity": Decimal("5"), "unit_price": Decimal("1200")}],
        )
        self.assertEqual(self.product.current_stock, Decimal("5"))
        sale = Sale.objects.get()
        from sales.services import delete_sale
        delete_sale(sale)
        self.assertEqual(self.product.current_stock, Decimal("10"))

    def test_adjustment_records_ledger(self):
        from inventory.models import StockAdjustment
        from inventory.services import create_stock_transaction

        adjustment = StockAdjustment.objects.create(
            adjustment_no="ADJ-0001",
            product=self.product,
            adjustment_type=StockTransaction.DAMAGE,
            quantity=Decimal("2"),
            reason="spilled",
            created_by=self.user,
        )
        self.assertEqual(adjustment.adjustment_type, StockTransaction.DAMAGE)
        create_stock_transaction(
            self.product,
            StockTransaction.DAMAGE,
            Decimal("2"),
            reference=adjustment,
            note="spilled",
            created_by=self.user,
        )
        self.assertEqual(self.product.current_stock, Decimal("8"))


class ExpenseTests(TestCase):
    def test_expense_creation(self):
        expense = Expense.objects.create(title="Rent", amount=Decimal("5000"), expense_date=date.today())
        self.assertEqual(str(expense), "Rent: 5000")