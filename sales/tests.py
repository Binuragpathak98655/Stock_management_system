from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts.models import AuditLog
from customers.models import Customer
from inventory.models import StockTransaction
from inventory.services import InsufficientStockError
from products.models import Brand, Category, Product, Unit
from purchases.services import create_purchase, post_purchase
from sales.models import Sale, SaleItem, SaleReturn, SaleReturnItem
from sales.services import (
    calculate_sale_item,
    calculate_sale_totals,
    cancel_sale,
    create_sale,
    create_sale_return,
    post_sale,
    record_sale_payment,
)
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

    def make_purchase(self, quantity=Decimal("20"), paid=Decimal("0"), tax_rate=Decimal("0")):
        purchase = create_purchase(
            None,
            self.supplier,
            date.today(),
            [{"product": self.product, "quantity": quantity, "unit_price": Decimal("1000")}],
            tax_rate=tax_rate,
            paid_amount=paid,
        )
        return post_purchase(purchase)

    def make_sale(self, quantity=Decimal("5"), unit_price=Decimal("1200"), sale_type=Sale.SaleType.CREDIT, paid_amount=Decimal("0"), discount=Decimal("0"), tax_rate=Decimal("0"), **item_extra):
        return create_sale(
            None,
            self.customer,
            date.today(),
            [{"product": self.product, "quantity": quantity, "unit_price": unit_price, **item_extra}],
            sale_type=sale_type,
            discount=discount,
            tax_rate=tax_rate,
            paid_amount=paid_amount,
        )


class SaleWorkflowTests(SetupMixin, TestCase):
    def test_open_and_purchase_and_sale(self):
        """10 + 20 - 5 = 25, with draft → post workflow."""
        purchase = self.make_purchase()
        self.assertEqual(self.product.current_stock, Decimal("30"))
        self.assertEqual(purchase.grand_total, Decimal("20000"))

        sale = self.make_sale(tax_rate=Decimal("5"))
        self.assertEqual(sale.status, Sale.Status.DRAFT)
        self.assertEqual(self.product.current_stock, Decimal("30"), "drafts must not affect stock")
        self.assertEqual(sale.grand_total, Decimal("6300"))

        post_sale(sale, created_by=self.user)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.POSTED)
        self.assertEqual(self.product.current_stock, Decimal("25"))
        self.assertEqual(SaleItem.objects.get(sale=sale, product=self.product).unit_cost, Decimal("1000"))

    def test_draft_has_no_ledger_entries(self):
        sale = self.make_sale()
        self.assertEqual(StockTransaction.objects.filter(reference_number=sale.invoice_no).count(), 0)
        post_sale(sale)
        self.assertEqual(StockTransaction.objects.filter(reference_number=sale.invoice_no).count(), 1)
        self.assertEqual(StockTransaction.objects.get(reference_number=sale.invoice_no).transaction_type, StockTransaction.SALE)

    def test_post_rejects_insufficient_stock(self):
        sale = self.make_sale(quantity=Decimal("100"))
        with self.assertRaises(InsufficientStockError):
            post_sale(sale, created_by=self.user)
        self.assertEqual(self.product.current_stock, Decimal("10"))
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.DRAFT)
        self.assertEqual(StockTransaction.objects.filter(reference_number=sale.invoice_no).count(), 0)

    def test_post_twice_rejected(self):
        sale = self.make_sale()
        post_sale(sale, created_by=self.user)
        with self.assertRaises(ValueError):
            post_sale(sale, created_by=self.user)
        self.assertEqual(self.product.current_stock, Decimal("5"))

    def test_post_without_items_rejected(self):
        sale = self.make_sale()
        sale.items.all().delete()
        with self.assertRaises(ValueError):
            post_sale(sale)

    def test_delete_draft_only(self):
        sale = self.make_sale()
        sale.delete()
        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(self.product.current_stock, Decimal("10"))

    def test_delete_posted_rejected(self):
        sale = self.make_sale()
        post_sale(sale)
        from sales.services import delete_sale

        with self.assertRaises(ValueError):
            delete_sale(sale)
        self.assertEqual(Sale.objects.count(), 1)

    def test_cancel_sale_reverses_stock(self):
        sale = self.make_sale()
        post_sale(sale)
        self.assertEqual(self.product.current_stock, Decimal("5"))
        cancelled = cancel_sale(sale, created_by=self.user)
        self.assertEqual(cancelled.status, Sale.Status.CANCELLED)
        self.assertEqual(self.product.current_stock, Decimal("10"))
        with self.assertRaises(ValueError):
            cancel_sale(sale, created_by=self.user)

    def test_cancel_sale_reverses_payments(self):
        """A cancelled sale must not leave a phantom receivable/credit: the
        payment recorded at posting is reversed and paid_amount reset."""
        from customers.models import CustomerPayment

        sale = self.make_sale(sale_type=Sale.SaleType.CASH, paid_amount=Decimal("6000"), tax_rate=Decimal("0"))
        post_sale(sale, created_by=self.user)
        self.assertEqual(CustomerPayment.objects.count(), 1)
        self.assertEqual(self.customer.receivables, Decimal("0"))
        cancel_sale(sale, created_by=self.user)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.CANCELLED)
        self.assertEqual(sale.paid_amount, Decimal("0"))
        self.assertEqual(CustomerPayment.objects.count(), 0)
        self.assertEqual(self.customer.receivables, Decimal("0"))

    def test_stock_entry_uses_sale_date_not_post_date(self):
        """Stock ledger entries must carry the invoice date, not the posting
        date, so date-based stock reports are accurate for late postings."""
        from datetime import timedelta

        past = date.today() - timedelta(days=5)
        sale = create_sale(
            None,
            self.customer,
            past,
            [{"product": self.product, "quantity": Decimal("5"), "unit_price": Decimal("1200"), "vat_rate": Decimal("0")}],
            sale_type=Sale.SaleType.CREDIT,
        )
        post_sale(sale, created_by=self.user)
        entry = StockTransaction.objects.get(transaction_type=StockTransaction.SALE)
        self.assertEqual(entry.transaction_date, past)

    def test_cancel_sale_with_returns_rejected(self):
        sale = self.make_sale()
        post_sale(sale)
        create_sale_return(sale, self.product, Decimal("2"), "change of mind", created_by=self.user)
        with self.assertRaises(ValueError):
            cancel_sale(sale, created_by=self.user)


class SaleReturnTests(SetupMixin, TestCase):
    def test_return_restores_stock_and_credits_customer(self):
        sale = self.make_sale()
        post_sale(sale)
        self.assertEqual(self.product.current_stock, Decimal("5"))
        ret = create_sale_return(sale, self.product, Decimal("2"), "customer changed mind", created_by=self.user)
        self.assertEqual(self.product.current_stock, Decimal("7"))
        self.assertEqual(ret.return_number, "RTN-0001")
        self.assertEqual(ret.grand_total, Decimal("2400"))
        self.assertEqual(SaleReturnItem.objects.get(sale_return=ret).line_total, Decimal("2400"))
        self.assertEqual(self.customer.receivables, Decimal("3600"), "customer owes the remaining 3 units")

    def test_return_limits(self):
        sale = self.make_sale()
        post_sale(sale)
        with self.assertRaises(ValueError):
            create_sale_return(sale, self.product, Decimal("6"), "too much", created_by=self.user)
        create_sale_return(sale, self.product, Decimal("3"), "partial", created_by=self.user)
        with self.assertRaises(ValueError):
            create_sale_return(sale, self.product, Decimal("3"), "exceeds remaining", created_by=self.user)

    def test_returns_only_on_posted(self):
        sale = self.make_sale()
        with self.assertRaises(ValueError):
            create_sale_return(sale, self.product, Decimal("1"), "draft", created_by=self.user)

    def test_full_return_marks_returned(self):
        sale = self.make_sale()
        post_sale(sale)
        create_sale_return(sale, self.product, Decimal("5"), "all returned", created_by=self.user)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.RETURNED)
        self.assertEqual(self.product.current_stock, Decimal("10"))

    def test_return_restores_customer_balance_fully(self):
        sale = self.make_sale(tax_rate=Decimal("13"))
        post_sale(sale)
        due = sale.due_amount
        self.assertEqual(self.customer.receivables, due)
        create_sale_return(sale, self.product, Decimal("5"), "full refund", created_by=self.user)
        self.assertEqual(self.customer.receivables, Decimal("0"))


class SaleFinancialTests(SetupMixin, TestCase):
    def test_cash_sale_is_fully_paid(self):
        sale = self.make_sale(sale_type=Sale.SaleType.CASH, tax_rate=Decimal("13"))
        self.assertEqual(sale.status, Sale.Status.DRAFT)
        self.assertEqual(sale.paid_amount, sale.grand_total)
        self.assertEqual(sale.payment_status, Sale.PaymentStatus.PAID)
        post_sale(sale, created_by=self.user)
        self.assertEqual(self.customer.payments.count(), 1)
        self.assertEqual(self.customer.receivables, Decimal("0"))

    def test_credit_sale_due_and_payment(self):
        sale = self.make_sale(paid_amount=Decimal("3000"), tax_rate=Decimal("0"))
        self.assertEqual(sale.due_amount, Decimal("3000"))
        post_sale(sale, created_by=self.user)
        self.assertEqual(sale.payment_status, Sale.PaymentStatus.PARTIAL)
        self.assertEqual(self.customer.receivables, Decimal("3000"))
        self.assertEqual(self.customer.payments.count(), 1)
        record_sale_payment(sale, Decimal("3000"), date.today(), "CASH", created_by=self.user)
        self.assertEqual(self.customer.receivables, Decimal("0"))
        self.assertEqual(sale.payment_status, Sale.PaymentStatus.PAID)

    def test_payment_on_draft_or_cancelled_rejected(self):
        sale = self.make_sale()
        with self.assertRaises(ValueError):
            record_sale_payment(sale, Decimal("100"), date.today(), "CASH")
        post_sale(sale)
        cancel_sale(sale, created_by=self.user)
        with self.assertRaises(ValueError):
            record_sale_payment(sale, Decimal("100"), date.today(), "CASH")

    def test_per_item_discount_and_vat(self):
        sale = self.make_sale(quantity=Decimal("10"), unit_price=Decimal("100"), discount_percent=Decimal("10"), vat_rate=Decimal("13"))
        item = sale.items.get()
        self.assertEqual(item.discount_amount, Decimal("100"))
        self.assertEqual(item.taxable_amount, Decimal("900"))
        self.assertEqual(item.vat_amount, Decimal("117"))
        self.assertEqual(item.line_total, Decimal("1017"))
        self.assertEqual(sale.subtotal, Decimal("1000"))
        self.assertEqual(sale.taxable_amount, Decimal("900"))
        self.assertEqual(sale.tax, Decimal("117"))
        self.assertEqual(sale.grand_total, Decimal("1017"))

    def test_header_discount(self):
        sale = self.make_sale(quantity=Decimal("10"), unit_price=Decimal("100"), discount=Decimal("50"), tax_rate=Decimal("13"))
        self.assertEqual(sale.discount, Decimal("50"))
        self.assertEqual(sale.taxable_amount, Decimal("950"))
        self.assertEqual(sale.tax, Decimal("130"), "header VAT is the sum of per-line VAT")
        self.assertEqual(sale.grand_total, Decimal("1080"))

    def test_calculation_functions(self):
        b = calculate_sale_item(Decimal("10"), Decimal("100"), Decimal("80"), Decimal("10"), Decimal("13"))
        self.assertEqual(b["gross_amount"], Decimal("1000"))
        self.assertEqual(b["discount_amount"], Decimal("100"))
        self.assertEqual(b["taxable_amount"], Decimal("900"))
        self.assertEqual(b["vat_amount"], Decimal("117"))
        self.assertEqual(b["line_total"], Decimal("1017"))
        totals = calculate_sale_totals([b])
        self.assertEqual(totals["grand_total"], Decimal("1017"))
        with self.assertRaises(ValueError):
            calculate_sale_item(Decimal("10"), Decimal("100"), Decimal("80"), Decimal("110"), Decimal("13"))

    def test_cost_price_snapshot_at_sale_time(self):
        self.make_sale()
        self.product.purchase_price = Decimal("2000")
        self.product.save()
        item = SaleItem.objects.get()
        self.assertEqual(item.unit_cost, Decimal("1000"), "cost is the snapshot, not the current product price")

    def test_profit(self):
        sale = self.make_sale(quantity=Decimal("5"), unit_price=Decimal("1200"), tax_rate=Decimal("0"))
        post_sale(sale)
        self.assertEqual(sale.cogs, Decimal("5000"))
        self.assertEqual(sale.gross_profit, Decimal("1000"))


class CreditLimitTests(SetupMixin, TestCase):
    def test_credit_limit_enforced_on_post(self):
        self.customer.credit_limit = Decimal("5000")
        self.customer.save()
        sale1 = self.make_sale(quantity=Decimal("5"), unit_price=Decimal("1000"))
        post_sale(sale1)  # due 5000
        sale2 = self.make_sale(quantity=Decimal("1"), unit_price=Decimal("1000"))
        with self.assertRaises(ValueError):
            post_sale(sale2)
        sale2.refresh_from_db()
        self.assertEqual(sale2.status, Sale.Status.DRAFT)

    def test_credit_limit_zero_means_no_limit(self):
        self.customer.credit_limit = Decimal("0")
        self.customer.save()
        sale1 = self.make_sale(quantity=Decimal("5"), unit_price=Decimal("1000"))
        post_sale(sale1)
        sale2 = self.make_sale(quantity=Decimal("5"), unit_price=Decimal("1000"))
        post_sale(sale2)  # due 10000 > 0 limit, but 0 = unlimited
        self.assertEqual(self.customer.receivables, Decimal("10000"))

    def test_cash_sale_ignores_credit_limit(self):
        self.customer.credit_limit = Decimal("100")
        self.customer.save()
        sale = self.make_sale(quantity=Decimal("5"), unit_price=Decimal("2000"), sale_type=Sale.SaleType.CASH)
        post_sale(sale)


class AuditTests(SetupMixin, TestCase):
    def test_sale_audit_trail(self):
        sale = self.make_sale()
        post_sale(sale, created_by=self.user)
        cancel_sale(sale, created_by=self.user)
        events = list(AuditLog.objects.filter(object_ref=sale.invoice_no).order_by("id").values_list("event", flat=True))
        self.assertEqual(events, ["SALE_CREATED", "SALE_POSTED", "SALE_CANCELLED"])

    def test_return_audit_event(self):
        sale = self.make_sale()
        post_sale(sale, created_by=self.user)
        ret = create_sale_return(sale, self.product, Decimal("2"), "x", created_by=self.user)
        self.assertTrue(AuditLog.objects.filter(event="SALE_RETURNED", object_ref=sale.invoice_no, details__return_number=ret.return_number).exists())


class SaleViewTests(SetupMixin, TestCase):
    def test_staff_cannot_post(self):
        staff = User.objects.create_user("staff1", password="pass12345", role=User.Role.STAFF)
        self.client.login(username="staff1", password="pass12345")
        sale = self.make_sale()
        self.assertEqual(self.client.get(f"/sales/{sale.pk}/post/").status_code, 302)
        self.assertEqual(self.client.post(f"/sales/{sale.pk}/post/").status_code, 302)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.DRAFT)

    def test_manager_can_post(self):
        self.client.login(username="tester", password="pass12345")
        sale = self.make_sale()
        self.assertEqual(self.client.get(f"/sales/{sale.pk}/post/").status_code, 200)
        response = self.client.post(f"/sales/{sale.pk}/post/")
        self.assertEqual(response.status_code, 302)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.Status.POSTED)

    def test_unauth_redirected_to_login(self):
        sale = self.make_sale()
        self.assertEqual(self.client.get(f"/sales/{sale.pk}/").status_code, 302)

    def test_invoice_and_print_pages(self):
        sale = self.make_sale()
        self.client.login(username="tester", password="pass12345")
        self.assertEqual(self.client.get(f"/sales/{sale.pk}/invoice/").status_code, 200)
        self.assertEqual(self.client.get(f"/sales/{sale.pk}/print/").status_code, 200)

    def test_bs_date_only_creates_sale(self):
        # Regression: a fast submit can race the JS AD conversion, so the
        # server must accept the BS date and convert it itself.
        from billing.services import bs_date_string
        self.client.login(username="tester", password="pass12345")
        payload = {
            "customer": self.customer.pk,
            "party_pan": "",
            "sale_type": "CREDIT",
            "payment_mode": "CASH",
            "invoice_time": "",
            "reference_number": "",
            "discount": "0",
            "tax_rate": "13",
            "paid_amount": "0",
            "terms": "",
            "note": "",
            "product_id[]": [str(self.product.pk)],
            "quantity[]": ["2"],
            "unit_price[]": ["1200"],
            "discount_percent[]": ["0"],
            "vat_rate[]": ["13"],
            "description[]": [""],
            "hs_code[]": [""],
            "unit[]": [""],
            "package_quantity[]": ["0"],
            "package_unit[]": [""],
            "sale_date_bs": bs_date_string(date.today()),
            "action": "post",
        }
        resp = self.client.post("/sales/create/", payload)
        sale = Sale.objects.get()
        self.assertRedirects(resp, f"/sales/{sale.pk}/")
        self.assertEqual(sale.sale_date, date.today())
        self.assertEqual(sale.status, Sale.Status.POSTED)