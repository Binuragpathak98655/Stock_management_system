from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import StockTransaction
from billing.services import _money
from products.models import Brand, Category, Product, Unit
from purchases.models import Purchase, PurchaseItem, PurchaseReturn
from purchases.services import (
    calculate_purchase_item,
    calculate_purchase_totals,
    cancel_purchase,
    create_purchase,
    create_purchase_return,
    delete_purchase,
    post_purchase,
    record_purchase_payment,
)
from suppliers.models import Supplier, SupplierPayment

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
        self.supplier = Supplier.objects.create(name="ABC Suppliers", phone="01700000001")
        self.manager = User.objects.create_user("manager_t", password="pass12345", role=User.Role.MANAGER)
        self.staff = User.objects.create_user("staff_t", password="pass12345", role=User.Role.STAFF)

    def make_draft(self, quantity=Decimal("20"), unit_cost=Decimal("50000"), vat_rate=Decimal("13"), **kwargs):
        return create_purchase(
            None,
            self.supplier,
            date.today(),
            [{"product": self.product, "quantity": quantity, "unit_price": unit_cost, "vat_rate": vat_rate}],
            **kwargs,
        )


class PurchaseCalculationTests(SetupMixin, TestCase):
    def test_item_calculation_13_percent_vat(self):
        """20 x 50000 = 1,000,000; 13% VAT = 130,000; line total 1,130,000."""
        b = calculate_purchase_item(Decimal("20"), Decimal("50000"), 0, Decimal("13"))
        self.assertEqual(b["gross_amount"], Decimal("1000000.00"))
        self.assertEqual(b["discount_amount"], Decimal("0.00"))
        self.assertEqual(b["taxable_amount"], Decimal("1000000.00"))
        self.assertEqual(b["vat_amount"], Decimal("130000.00"))
        self.assertEqual(b["line_total"], Decimal("1130000.00"))

    def test_item_calculation_with_discount(self):
        """100 x 1000 = 100,000; 10% discount = 10,000; 13% VAT on 90,000 = 11,700."""
        b = calculate_purchase_item(Decimal("100"), Decimal("1000"), Decimal("10"), Decimal("13"))
        self.assertEqual(b["discount_amount"], Decimal("10000.00"))
        self.assertEqual(b["taxable_amount"], Decimal("90000.00"))
        self.assertEqual(b["vat_amount"], Decimal("11700.00"))
        self.assertEqual(b["line_total"], Decimal("101700.00"))

    def test_invalid_quantity_rejected(self):
        with self.assertRaises(ValueError):
            calculate_purchase_item(Decimal("0"), Decimal("100"))
        with self.assertRaises(ValueError):
            calculate_purchase_item(Decimal("-5"), Decimal("100"))

    def test_invalid_discount_rejected(self):
        with self.assertRaises(ValueError):
            calculate_purchase_item(Decimal("10"), Decimal("100"), Decimal("-1"))
        with self.assertRaises(ValueError):
            calculate_purchase_item(Decimal("10"), Decimal("100"), Decimal("101"))

    def test_invalid_vat_rejected(self):
        with self.assertRaises(ValueError):
            calculate_purchase_item(Decimal("10"), Decimal("100"), 0, Decimal("-5"))

    def test_totals(self):
        b1 = calculate_purchase_item(Decimal("20"), Decimal("50000"), 0, Decimal("13"))
        b2 = calculate_purchase_item(Decimal("10"), Decimal("1000"), Decimal("10"), Decimal("13"))
        totals = calculate_purchase_totals([b1, b2])
        self.assertEqual(totals["subtotal"], Decimal("1010000.00"))
        self.assertEqual(totals["discount"], Decimal("1000.00"))
        self.assertEqual(totals["taxable_amount"], Decimal("1009000.00"))
        self.assertEqual(totals["vat_amount"], Decimal("131170.00"))
        self.assertEqual(totals["grand_total"], Decimal("1140170.00"))


class PurchaseWorkflowTests(SetupMixin, TestCase):
    def test_create_draft_does_not_change_stock(self):
        draft = self.make_draft()
        self.assertEqual(draft.status, Purchase.Status.DRAFT)
        self.assertEqual(self.product.current_stock, Decimal("10"))
        self.assertEqual(StockTransaction.objects.filter(transaction_type=StockTransaction.PURCHASE).count(), 0)

    def test_post_purchase_increases_stock(self):
        draft = self.make_draft(quantity=Decimal("20"))
        posted = post_purchase(draft, created_by=self.manager)
        self.assertEqual(posted.status, Purchase.Status.POSTED)
        self.assertEqual(self.product.current_stock, Decimal("30"))
        self.assertEqual(posted.grand_total, Decimal("1130000.00"))

    def test_posting_twice_does_not_increase_stock_twice(self):
        draft = self.make_draft()
        post_purchase(draft, created_by=self.manager)
        with self.assertRaises(ValueError):
            post_purchase(draft, created_by=self.manager)
        self.assertEqual(self.product.current_stock, Decimal("30"))
        self.assertEqual(StockTransaction.objects.filter(transaction_type=StockTransaction.PURCHASE).count(), 1)

    def test_cancel_posted_purchase_reverses_stock(self):
        draft = self.make_draft(quantity=Decimal("20"))
        post_purchase(draft, created_by=self.manager)
        self.assertEqual(self.product.current_stock, Decimal("30"))
        cancelled = cancel_purchase(draft, created_by=self.manager)
        self.assertEqual(cancelled.status, Purchase.Status.CANCELLED)
        self.assertEqual(self.product.current_stock, Decimal("10"))
        self.assertEqual(StockTransaction.objects.filter(transaction_type=StockTransaction.PURCHASE_RETURN).count(), 1)
        self.assertEqual(StockTransaction.objects.filter(transaction_type=StockTransaction.PURCHASE).count(), 1)

    def test_cannot_cancel_draft(self):
        draft = self.make_draft()
        with self.assertRaises(ValueError):
            cancel_purchase(draft, created_by=self.manager)

    def test_cannot_cancel_purchase_with_returns(self):
        draft = self.make_draft(quantity=Decimal("20"))
        post_purchase(draft, created_by=self.manager)
        create_purchase_return(draft, self.product, Decimal("5"), "defect", created_by=self.manager)
        with self.assertRaises(ValueError):
            cancel_purchase(draft, created_by=self.manager)

    def test_purchase_return_limits(self):
        draft = self.make_draft(quantity=Decimal("20"))
        post_purchase(draft, created_by=self.manager)
        ret = create_purchase_return(draft, self.product, Decimal("5"), "damaged", created_by=self.manager)
        self.assertEqual(ret.quantity, Decimal("5"))
        self.assertEqual(self.product.current_stock, Decimal("25"))
        with self.assertRaises(ValueError):
            create_purchase_return(draft, self.product, Decimal("16"), "too much", created_by=self.manager)
        with self.assertRaises(ValueError):
            create_purchase_return(draft, self.product, Decimal("-3"), "negative", created_by=self.manager)

    def test_purchase_return_rejects_foreign_product(self):
        other = Product.objects.create(
            name="Mouse", sku="MOUSE-1", category=self.category, unit=self.unit, brand=self.brand,
            purchase_price=Decimal("10"), selling_price=Decimal("15"), opening_stock=Decimal("0"),
        )
        draft = self.make_draft()
        post_purchase(draft, created_by=self.manager)
        with self.assertRaises(ValueError):
            create_purchase_return(draft, other, Decimal("1"), "not in purchase", created_by=self.manager)

    def test_fully_returned_purchase_becomes_returned(self):
        draft = self.make_draft(quantity=Decimal("10"))
        post_purchase(draft, created_by=self.manager)
        create_purchase_return(draft, self.product, Decimal("10"), "full return", created_by=self.manager)
        draft.refresh_from_db()
        self.assertEqual(draft.status, Purchase.Status.RETURNED)

    def test_delete_only_allowed_on_draft(self):
        draft = self.make_draft()
        delete_purchase(draft)
        self.assertEqual(Purchase.objects.count(), 0)
        draft2 = self.make_draft()
        post_purchase(draft2, created_by=self.manager)
        with self.assertRaises(ValueError):
            delete_purchase(draft2)

    def test_paid_amount_cannot_exceed_grand_total(self):
        with self.assertRaises(ValueError):
            self.make_draft(quantity=Decimal("1"), unit_cost=Decimal("100"), vat_rate=Decimal("0"), paid_amount=Decimal("5000"))

    def test_purchase_return_reverses_vat_inclusive_amount(self):
        """A return must reverse the pro-rata line total INCLUDING VAT, so the
        supplier payable shrinks by the returned goods' full value (regression:
        previously only the pre-VAT rate was reversed, leaving the returned
        VAT stuck in the payable)."""
        draft = self.make_draft(quantity=Decimal("20"), unit_cost=Decimal("50000"), vat_rate=Decimal("13"))
        post_purchase(draft, created_by=self.manager)
        self.assertEqual(draft.grand_total, Decimal("1130000.00"))
        ret = create_purchase_return(draft, self.product, Decimal("5"), "damaged", created_by=self.manager)
        unit_line = draft.items.get().line_total / Decimal("20")  # 56,500 incl. VAT
        self.assertEqual(ret.amount, _money(Decimal("5") * unit_line))
        self.assertEqual(ret.amount, Decimal("282500.00"))
        self.assertEqual(self.supplier.outstanding_balance, Decimal("847500.00"))

    def test_payment_rejected_on_draft_purchase(self):
        draft = self.make_draft()
        with self.assertRaises(ValueError):
            record_purchase_payment(draft, Decimal("10"), date.today(), "CASH", created_by=self.manager)
        draft.refresh_from_db()
        self.assertEqual(draft.paid_amount, Decimal("0"))
        self.assertEqual(SupplierPayment.objects.count(), 0)

    def test_cancel_purchase_reverses_payments(self):
        draft = self.make_draft(quantity=Decimal("20"), unit_cost=Decimal("100"), vat_rate=Decimal("0"), paid_amount=Decimal("500"))
        post_purchase(draft, created_by=self.manager)
        self.assertEqual(SupplierPayment.objects.count(), 1)
        cancel_purchase(draft, created_by=self.manager)
        draft.refresh_from_db()
        self.assertEqual(draft.status, Purchase.Status.CANCELLED)
        self.assertEqual(draft.paid_amount, Decimal("0"))
        self.assertEqual(SupplierPayment.objects.count(), 0)
        self.assertEqual(self.supplier.outstanding_balance, Decimal("0"))

    def test_stock_entry_uses_purchase_date_not_post_date(self):
        """Stock ledger entries must carry the invoice date, not the posting
        date, so date-based stock reports are accurate for late postings."""
        from datetime import timedelta

        past = date.today() - timedelta(days=5)
        draft = create_purchase(
            None,
            self.supplier,
            past,
            [{"product": self.product, "quantity": Decimal("20"), "unit_price": Decimal("100"), "vat_rate": Decimal("0")}],
        )
        post_purchase(draft, created_by=self.manager)
        entry = StockTransaction.objects.get(transaction_type=StockTransaction.PURCHASE)
        self.assertEqual(entry.transaction_date, past)

    def test_invoice_numbers_are_sequential_and_unique(self):
        d1 = self.make_draft()
        d2 = self.make_draft()
        self.assertEqual(d1.invoice_no, "PUR-0001")
        self.assertEqual(d2.invoice_no, "PUR-0002")


class PurchaseLedgerTests(SetupMixin, TestCase):
    def test_ledger_running_balance(self):
        from inventory.services import get_stock_ledger

        draft = self.make_draft(quantity=Decimal("20"))
        post_purchase(draft, created_by=self.manager)
        ledger = get_stock_ledger(self.product)
        balances = [row["balance"] for row in ledger]
        self.assertEqual(balances, [Decimal("10"), Decimal("30")])
        create_purchase_return(draft, self.product, Decimal("5"), "damaged", created_by=self.manager)
        ledger = get_stock_ledger(self.product)
        balances = [row["balance"] for row in ledger]
        self.assertEqual(balances, [Decimal("10"), Decimal("30"), Decimal("25")])
        self.assertEqual(ledger[-1]["entry"].transaction_type, StockTransaction.PURCHASE_RETURN)

    def test_audit_log_written(self):
        from accounts.models import AuditLog

        draft = self.make_draft()
        post_purchase(draft, created_by=self.manager)
        cancel_purchase(draft, created_by=self.manager)
        events = list(AuditLog.objects.values_list("event", flat=True))
        self.assertIn("PURCHASE_CREATED", events)
        self.assertIn("PURCHASE_POSTED", events)
        self.assertIn("PURCHASE_CANCELLED", events)


class PurchaseViewTests(SetupMixin, TestCase):
    def _post_payload(self, action="draft"):
        return {
            "supplier": self.supplier.pk,
            "purchase_date": date.today().isoformat(),
            "discount": "0",
            "tax_rate": "13",
            "paid_amount": "0",
            "note": "",
            "action": action,
            "product_id[]": [str(self.product.pk)],
            "quantity[]": ["20"],
            "unit_price[]": ["50000"],
            "discount_percent[]": ["0"],
            "vat_rate[]": ["13"],
        }

    def test_unauthenticated_redirects_to_login(self):
        for url in [
            reverse("purchases:purchase_list"),
            reverse("purchases:purchase_create"),
        ]:
            resp = self.client.get(url)
            self.assertIn(resp.status_code, (302, 403))
            self.assertTrue(resp.url.startswith(reverse("accounts:login")) if resp.status_code == 302 else True)

    def test_staff_cannot_post_purchase(self):
        self.client.force_login(self.staff)
        draft = self.make_draft()
        resp = self.client.post(reverse("purchases:purchase_post", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, Purchase.Status.DRAFT)
        self.assertEqual(self.product.current_stock, Decimal("10"))
        self.assertIn(resp.status_code, (302, 403))

    def test_staff_cannot_cancel_purchase(self):
        self.client.force_login(self.staff)
        draft = self.make_draft()
        post_purchase(draft, created_by=self.manager)
        resp = self.client.post(reverse("purchases:purchase_cancel", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, Purchase.Status.POSTED)
        self.assertIn(resp.status_code, (302, 403))

    def test_manager_can_save_draft(self):
        self.client.force_login(self.manager)
        resp = self.client.post(reverse("purchases:purchase_create"), self._post_payload("draft"))
        purchase = Purchase.objects.get()
        self.assertRedirects(resp, reverse("purchases:purchase_detail", args=[purchase.pk]))
        self.assertEqual(purchase.status, Purchase.Status.DRAFT)
        self.assertEqual(self.product.current_stock, Decimal("10"))

    def test_manager_can_create_and_post_purchase(self):
        self.client.force_login(self.manager)
        resp = self.client.post(reverse("purchases:purchase_create"), self._post_payload("post"))
        purchase = Purchase.objects.get()
        self.assertRedirects(resp, reverse("purchases:purchase_detail", args=[purchase.pk]))
        self.assertEqual(purchase.status, Purchase.Status.POSTED)
        self.assertEqual(self.product.current_stock, Decimal("30"))

    def test_closed_year_in_other_company_does_not_block_purchase(self):
        # Regression: a closed financial year belonging to another company
        # must not block purchases in this company (no FY configured here).
        from company.models import Company, FinancialYear
        other = Company.objects.create(name="Other Firm")
        FinancialYear.objects.create(
            company=other,
            name="2083/84",
            start_date=date(2026, 7, 17),
            end_date=date(2027, 7, 16),
            is_active=True,
            is_closed=True,
        )
        self.client.force_login(self.manager)
        resp = self.client.post(reverse("purchases:purchase_create"), self._post_payload("post"))
        purchase = Purchase.objects.get()
        self.assertRedirects(resp, reverse("purchases:purchase_detail", args=[purchase.pk]))
        self.assertEqual(purchase.status, Purchase.Status.POSTED)

    def test_bs_date_only_creates_purchase(self):
        # Regression: a fast submit can race the JS AD conversion, so the
        # server must accept the BS date and convert it itself.
        from billing.services import bs_date_string
        self.client.force_login(self.manager)
        payload = self._post_payload("post")
        payload.pop("purchase_date")
        payload["purchase_date_bs"] = bs_date_string(date.today())
        resp = self.client.post(reverse("purchases:purchase_create"), payload)
        purchase = Purchase.objects.get()
        self.assertRedirects(resp, reverse("purchases:purchase_detail", args=[purchase.pk]))
        self.assertEqual(purchase.purchase_date, date.today())
        self.assertEqual(purchase.status, Purchase.Status.POSTED)

    def test_invalid_bs_date_is_rejected(self):
        self.client.force_login(self.manager)
        payload = self._post_payload("draft")
        payload.pop("purchase_date")
        payload["purchase_date_bs"] = "2083/13/01"
        resp = self.client.post(reverse("purchases:purchase_create"), payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Purchase.objects.count(), 0)

    def test_post_endpoint(self):
        self.client.force_login(self.manager)
        draft = self.make_draft()
        resp = self.client.post(reverse("purchases:purchase_post", args=[draft.pk]))
        self.assertRedirects(resp, reverse("purchases:purchase_detail", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, Purchase.Status.POSTED)
        self.assertEqual(self.product.current_stock, Decimal("30"))

    def test_cancel_endpoint(self):
        self.client.force_login(self.manager)
        draft = self.make_draft()
        post_purchase(draft, created_by=self.manager)
        resp = self.client.post(reverse("purchases:purchase_cancel", args=[draft.pk]))
        self.assertRedirects(resp, reverse("purchases:purchase_detail", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.status, Purchase.Status.CANCELLED)
        self.assertEqual(self.product.current_stock, Decimal("10"))

    def test_list_filters(self):
        self.client.force_login(self.manager)
        self.make_draft()
        resp = self.client.get(reverse("purchases:purchase_list"), {"status": "DRAFT"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "PUR-0001")
        resp = self.client.get(reverse("purchases:purchase_list"), {"status": "POSTED"})
        self.assertNotContains(resp, "PUR-0001")

    def test_print_page(self):
        self.client.force_login(self.manager)
        draft = self.make_draft()
        resp = self.client.get(reverse("purchases:purchase_print", args=[draft.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "PUR-0001")

    def test_zero_quantity_rejected_in_form(self):
        self.client.force_login(self.manager)
        payload = self._post_payload("post")
        payload["quantity[]"] = ["0"]
        resp = self.client.post(reverse("purchases:purchase_create"), payload)
        self.assertEqual(Purchase.objects.count(), 0)
        self.assertEqual(self.product.current_stock, Decimal("10"))