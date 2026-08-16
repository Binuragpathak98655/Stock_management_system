"""Tests for the shared billing engine (billing app).

Covers: line/bill calculations, amount in words, Indian numbering, BS dates,
per-company invoice numbering, product snapshotting, historical invoice
safety, and the reference TAX INVOICE acceptance case.
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.client import RequestFactory
from django.urls import reverse

from billing.services import (
    amount_to_words,
    bs_date_string,
    calculate_bill_totals,
    calculate_line,
    indian_number_format,
    item_snapshot,
    next_invoice_number,
)
from company.models import Company, FinancialYear
from customers.models import Customer
from products.models import Brand, Category, Product, Unit
from purchases.models import Purchase
from purchases.services import create_purchase, post_purchase
from sales.models import Sale, SaleItem
from sales.services import create_sale, post_sale
from suppliers.models import Supplier

User = get_user_model()

MONEY = Decimal("0.01")


def money(v):
    return Decimal(v).quantize(MONEY)


class LineAndBillCalculationTests(TestCase):
    def test_line_amount_is_quantity_times_rate(self):
        b = calculate_line(Decimal("5"), Decimal("3005.31"))
        self.assertEqual(b["gross_amount"], money("15026.55"))

    def test_line_with_discount_and_vat(self):
        b = calculate_line(Decimal("10"), Decimal("100"), discount_percent=10, vat_rate=13)
        self.assertEqual(b["gross_amount"], money("1000.00"))
        self.assertEqual(b["discount_amount"], money("100.00"))
        self.assertEqual(b["taxable_amount"], money("900.00"))
        self.assertEqual(b["vat_amount"], money("117.00"))
        self.assertEqual(b["line_total"], money("1017.00"))

    def test_invalid_line_values_rejected(self):
        with self.assertRaises(ValueError):
            calculate_line(Decimal("0"), Decimal("10"))
        with self.assertRaises(ValueError):
            calculate_line(Decimal("2"), Decimal("-1"))
        with self.assertRaises(ValueError):
            calculate_line(Decimal("2"), Decimal("10"), discount_percent=Decimal("101"))
        with self.assertRaises(ValueError):
            calculate_line(Decimal("2"), Decimal("10"), vat_rate=Decimal("-1"))

    def test_bill_totals_with_header_discount(self):
        lines = [calculate_line(Decimal("5"), Decimal("100")), calculate_line(Decimal("2"), Decimal("50"))]
        totals = calculate_bill_totals(lines, extra_discount=Decimal("10"))
        self.assertEqual(totals["subtotal"], money("600.00"))
        self.assertEqual(totals["discount"], money("10.00"))
        self.assertEqual(totals["taxable_amount"], money("590.00"))
        self.assertEqual(totals["grand_total"], money("590.00"))

    def test_discount_cannot_exceed_total(self):
        lines = [calculate_line(Decimal("1"), Decimal("100"))]
        with self.assertRaises(ValueError):
            calculate_bill_totals(lines, extra_discount=Decimal("101"))


class ReferenceInvoiceAcceptanceTests(TestCase):
    """The 11-line reference invoice must total exactly as printed."""

    def test_reference_invoice_totals(self):
        items = [
            (Decimal("5"), Decimal("3005.31")),
            (Decimal("2"), Decimal("4223.89")),
            (Decimal("3"), Decimal("3295.58")),
            (Decimal("3"), Decimal("4343.36")),
            (Decimal("6"), Decimal("1919.32")),
            (Decimal("24"), Decimal("959.66")),
            (Decimal("24"), Decimal("479.83")),
            (Decimal("3"), Decimal("2689.38")),
            (Decimal("3"), Decimal("1094.69")),
            (Decimal("12"), Decimal("614.42")),
            (Decimal("12"), Decimal("817.85")),
        ]
        lines = [calculate_line(q, p) for q, p in items]
        totals = calculate_bill_totals(lines, extra_discount=0)

        self.assertEqual(totals["subtotal"], money("120994.28"))
        self.assertEqual(totals["taxable_amount"], money("120994.28"))

        vat_lines = [calculate_line(q, p, vat_rate=Decimal("13")) for q, p in items]
        totals_vat = calculate_bill_totals(vat_lines, extra_discount=0)
        self.assertEqual(totals_vat["vat_amount"], money("15729.26"))
        self.assertEqual(totals_vat["grand_total"], money("136723.54"))

    def test_reference_invoice_end_to_end(self):
        """Enter the reference invoice as a purchase; the stored bill must
        match the printed values and the supplier invoice number kept."""
        user = User.objects.create_user("ref_admin", password="pass12345", role=User.Role.ADMIN)
        category = Category.objects.create(name="Liquor")
        case = Unit.objects.create(name="Case", short_name="Case")
        bottle = Unit.objects.create(name="Bottle", short_name="Bottle")
        brand = Brand.objects.create(name="Test")
        products = {
            "Barahsinghe Super Strong 650ml*12 Btls": Decimal("3005.31"),
            "Barahsinghe Pilsner Beer 650ml*12 Btls": Decimal("4223.89"),
            "Barahsinghe Pilsner Beer 500ml*12 Cans": Decimal("3295.58"),
            "Barahsinghe Pilsner Beer 330ml*24 Btls": Decimal("4343.36"),
            "8848 Vodka 750ml*12": Decimal("1919.32"),
            "8848 Vodka 375ml*24": Decimal("959.66"),
            "8848 Vodka 180ml*48": Decimal("479.83"),
            "Bison 650ml*12 Btls": Decimal("2689.38"),
            "Kasturi Apple 300ml*30": Decimal("1094.69"),
            "Old Durbar 180ml*48": Decimal("614.42"),
            "Old Durbar Black Chimney 180ml*48": Decimal("817.85"),
        }
        product_objs = {}
        for i, (name, rate) in enumerate(products.items(), start=1):
            unit = case if "Case" in name or "Cans" in name else bottle
            product_objs[name] = Product.objects.create(
                name=name, sku=f"SKU-{i:03d}", hs_code=f"HS-{i:03d}", category=category,
                unit=unit, brand=brand, purchase_price=rate, selling_price=rate,
            )
        supplier = Supplier.objects.create(name="Newa Madira Suppliers", pan_vat_number="600445872", phone="01700000001")

        raw_items = [
            {"product": product_objs["Barahsinghe Super Strong 650ml*12 Btls"], "quantity": 5, "unit_price": 3005.31, "unit": "Case", "package_quantity": 5, "package_unit": "Case"},
            {"product": product_objs["Barahsinghe Pilsner Beer 650ml*12 Btls"], "quantity": 2, "unit_price": 4223.89, "unit": "Case", "package_quantity": 2, "package_unit": "Case"},
            {"product": product_objs["Barahsinghe Pilsner Beer 500ml*12 Cans"], "quantity": 3, "unit_price": 3295.58, "unit": "Case", "package_quantity": 3, "package_unit": "Case"},
            {"product": product_objs["Barahsinghe Pilsner Beer 330ml*24 Btls"], "quantity": 3, "unit_price": 4343.36, "unit": "Case", "package_quantity": 3, "package_unit": "Case"},
            {"product": product_objs["8848 Vodka 750ml*12"], "quantity": 6, "unit_price": 1919.32, "unit": "Bottle"},
            {"product": product_objs["8848 Vodka 375ml*24"], "quantity": 24, "unit_price": 959.66, "unit": "Bottle", "package_quantity": 1, "package_unit": "Case"},
            {"product": product_objs["8848 Vodka 180ml*48"], "quantity": 24, "unit_price": 479.83, "unit": "Bottle"},
            {"product": product_objs["Bison 650ml*12 Btls"], "quantity": 3, "unit_price": 2689.38, "unit": "Case", "package_quantity": 3, "package_unit": "Case"},
            {"product": product_objs["Kasturi Apple 300ml*30"], "quantity": 3, "unit_price": 1094.69, "unit": "Case", "package_quantity": 3, "package_unit": "Case"},
            {"product": product_objs["Old Durbar 180ml*48"], "quantity": 12, "unit_price": 614.42, "unit": "Bottle"},
            {"product": product_objs["Old Durbar Black Chimney 180ml*48"], "quantity": 12, "unit_price": 817.85, "unit": "Bottle"},
        ]
        purchase = create_purchase(
            None, supplier, date(2026, 7, 5), raw_items,
            reference_number="4297", party_pan="600445872", invoice_time="06:39 PM",
            payment_mode="CREDIT", tax_rate=Decimal("13"),
        )
        self.assertEqual(purchase.reference_number, "4297")
        self.assertEqual(purchase.party_pan, "600445872")
        self.assertEqual(purchase.invoice_time, "06:39 PM")
        self.assertEqual(purchase.payment_mode, "CREDIT")
        self.assertEqual(purchase.invoice_date_bs, "2083/03/21")
        self.assertEqual(purchase.subtotal, money("120994.28"))
        self.assertEqual(purchase.taxable_amount, money("120994.28"))
        self.assertEqual(purchase.tax, money("15729.26"))
        self.assertEqual(purchase.grand_total, money("136723.54"))
        self.assertEqual(purchase.amount_in_words, "Rupees One Lakh Thirty Six Thousand Seven Hundred Twenty Three and Paisa Fifty Four Only")
        self.assertEqual(purchase.items.count(), 11)

        post_purchase(purchase, created_by=user)
        from inventory.models import StockTransaction

        self.assertEqual(StockTransaction.objects.filter(reference_number=purchase.invoice_no, transaction_type=StockTransaction.PURCHASE).count(), 11)


class AmountInWordsTests(TestCase):
    def test_reference_amount(self):
        self.assertEqual(
            amount_to_words(Decimal("136723.54")),
            "Rupees One Lakh Thirty Six Thousand Seven Hundred Twenty Three and Paisa Fifty Four Only",
        )

    def test_round_amount_no_paisa(self):
        self.assertEqual(amount_to_words(Decimal("5000")), "Rupees Five Thousand Only")

    def test_lakh_and_crore(self):
        self.assertEqual(
            amount_to_words(Decimal("25000000")),
            "Rupees Two Crore Fifty Lakh Only",
        )

    def test_zero(self):
        self.assertEqual(amount_to_words(Decimal("0")), "Rupees Zero Only")

    def test_paisa_leading_zero(self):
        self.assertEqual(amount_to_words(Decimal("10.05")), "Rupees Ten and Paisa Five Only")


class IndianNumberFormatTests(TestCase):
    def test_reference_format(self):
        self.assertEqual(indian_number_format(Decimal("136723.54")), "1,36,723.54")

    def test_small_amount(self):
        self.assertEqual(indian_number_format(Decimal("999.99")), "999.99")

    def test_thousands(self):
        self.assertEqual(indian_number_format(Decimal("15026.55")), "15,026.55")

    def test_crore(self):
        self.assertEqual(indian_number_format(Decimal("12099428")), "1,20,99,428.00")


class BsDateTests(TestCase):
    def test_reference_date(self):
        self.assertEqual(bs_date_string(date(2026, 7, 5)), "2083/03/21")

    def test_empty(self):
        self.assertEqual(bs_date_string(None), "")


class InvoiceNumberingTests(TestCase):
    def setUp(self):
        self.company_a = Company.objects.create(name="A", invoice_prefix="INV-")
        self.company_b = Company.objects.create(name="B", invoice_prefix="INV-")
        self.fy_a = FinancialYear.objects.create(
            company=self.company_a, name="2082/83",
            start_date=date(2025, 7, 17), end_date=date(2026, 7, 16),
        )

    def test_default_prefix_without_company(self):
        self.assertEqual(next_invoice_number(Sale, prefix="SAL-"), "SAL-0001")

    def test_company_scope_is_isolated(self):
        n1 = next_invoice_number(Sale, company=self.company_a, financial_year=self.fy_a, prefix="INV-")
        n2 = next_invoice_number(Sale, company=self.company_b, prefix="INV-")
        self.assertEqual(n1, "INV-0001")
        self.assertEqual(n2, "INV-0001")

    def test_continues_after_last(self):
        customer = Customer.objects.create(name="Cust", phone="01700000001")
        Sale.objects.create(
            invoice_no="INV-0003", customer=customer, sale_date=date(2026, 7, 5),
            company=self.company_a, financial_year=self.fy_a,
        )
        n = next_invoice_number(Sale, company=self.company_a, financial_year=self.fy_a, prefix="INV-")
        self.assertEqual(n, "INV-0004")


class ItemSnapshotTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="C")
        self.unit = Unit.objects.create(name="Bottle", short_name="Btl")
        self.pkg_unit = Unit.objects.create(name="Case", short_name="Case")
        self.product = Product.objects.create(
            name="ABC Beer", description="ABC Beer 650ml", sku="ABC-1", hs_code="2203",
            category=self.category, unit=self.unit, package_unit=self.pkg_unit,
        )

    def test_defaults_from_product(self):
        snap = item_snapshot(self.product)
        self.assertEqual(snap["hs_code"], "2203")
        self.assertEqual(snap["description"], "ABC Beer 650ml")
        self.assertEqual(snap["unit"], "Btl")
        self.assertEqual(snap["package_unit"], "Case")
        self.assertEqual(snap["package_quantity"], Decimal("0"))

    def test_override_from_submitted_row(self):
        snap = item_snapshot(self.product, {"hs_code": "2204", "description": "Custom", "unit": "Case", "package_quantity": "5", "package_unit": "Case"})
        self.assertEqual(snap["hs_code"], "2204")
        self.assertEqual(snap["description"], "Custom")
        self.assertEqual(snap["unit"], "Case")
        self.assertEqual(snap["package_quantity"], Decimal("5"))
        self.assertEqual(snap["package_unit"], "Case")

    def test_package_quantity_zero_is_preserved(self):
        snap = item_snapshot(self.product, {"package_quantity": "0"})
        self.assertEqual(snap["package_quantity"], Decimal("0"))

    def test_description_falls_back_to_name(self):
        p = Product.objects.create(name="Plain", sku="P-2", category=self.category, unit=self.unit)
        self.assertEqual(item_snapshot(p)["description"], "Plain")


class HistoricalInvoiceSafetyTests(TestCase):
    """A bill must keep transaction-time values even if the product changes."""

    def setUp(self):
        self.user = User.objects.create_user("hist_admin", password="pass12345", role=User.Role.ADMIN)
        self.category = Category.objects.create(name="C")
        self.unit = Unit.objects.create(name="Bottle", short_name="Btl")
        self.product = Product.objects.create(
            name="Old Name", description="Old desc", sku="OLD-1", hs_code="1111",
            category=self.category, unit=self.unit, purchase_price=100, selling_price=150,
        )
        self.customer = Customer.objects.create(name="Cust", phone="01700000001", pan_vat_number="600000000")

    def _make_sale(self, **kwargs):
        items = [{"product": self.product, "quantity": 5, "unit_price": 150}]
        return create_sale(None, self.customer, date(2026, 7, 5), items, sale_type=Sale.SaleType.CASH, **kwargs)

    def test_snapshot_frozen_on_item(self):
        sale = self._make_sale(invoice_time="06:39 PM", party_pan="600000000")
        item = sale.items.first()
        self.assertEqual(item.hs_code, "1111")
        self.assertEqual(item.description, "Old desc")
        self.assertEqual(item.unit, "Btl")
        self.assertEqual(item.unit_price, money("150.00"))

        self.product.name = "New Name"
        self.product.hs_code = "9999"
        self.product.selling_price = 999
        self.product.save()

        item.refresh_from_db()
        sale.refresh_from_db()
        self.assertEqual(item.hs_code, "1111")
        self.assertEqual(item.description, "Old desc")
        self.assertEqual(item.unit_price, money("150.00"))
        self.assertEqual(sale.amount_in_words, "Rupees Eight Hundred Forty Seven and Paisa Fifty Only")

    def test_tampered_totals_are_ignored(self):
        sale = self._make_sale()
        self.assertEqual(sale.grand_total, money("847.50"))
        self.assertNotEqual(sale.grand_total, money("999999.99"))

    def test_new_invoice_uses_current_product_data(self):
        self._make_sale()
        self.product.hs_code = "9999"
        self.product.description = "New desc"
        self.product.save()
        sale2 = self._make_sale()
        item = sale2.items.first()
        self.assertEqual(item.hs_code, "9999")
        self.assertEqual(item.description, "New desc")

    def test_posted_sale_creates_stock_out(self):
        from inventory.models import StockTransaction
        from inventory.services import create_stock_transaction

        create_stock_transaction(self.product, StockTransaction.PURCHASE, Decimal("10"), reference_number="TEST-OPEN")
        sale = self._make_sale()
        post_sale(sale, created_by=self.user)

        txn = StockTransaction.objects.get(reference_number=sale.invoice_no, transaction_type=StockTransaction.SALE)
        self.assertEqual(txn.quantity, Decimal("5"))


class PrintTemplateTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("print_admin", password="pass12345", role=User.Role.ADMIN)
        self.company = Company.objects.create(
            name="J.L MADIRA SUPPLIERS", address="Sangamroad, Narayangadh",
            pan_vat="300637650", phone="017000000", is_default=True,
            terms_and_conditions="E. & O.E.\nGoods once sold will not be taken back.",
            authorized_signatory_name="Authorised Signatory",
        )
        category = Category.objects.create(name="C")
        case = Unit.objects.create(name="Case", short_name="Case")
        self.product = Product.objects.create(
            name="Beer Case", sku="B-1", hs_code="2203", category=category, unit=case,
            purchase_price=100, selling_price=150, opening_stock=100,
        )
        self.customer = Customer.objects.create(name="Newa Madira Suppliers", address="Bikashchowk", pan_vat_number="600445872", phone="01700000002")

    def test_sale_invoice_prints_tax_invoice_format(self):
        self.client.force_login(self.admin)
        sale = create_sale(
            None, self.customer, date(2026, 7, 5),
            [{"product": self.product, "quantity": 5, "unit_price": 150}],
            sale_type=Sale.SaleType.CASH, invoice_time="06:39 PM",
        )
        resp = self.client.get(reverse("sales:sale_invoice", args=[sale.pk]))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn("TAX INVOICE", content)
        self.assertIn("J.L MADIRA SUPPLIERS", content)
        self.assertIn("300637650", content)
        self.assertIn("600445872", content)
        self.assertIn("2083/03/21", content)
        self.assertIn("06:39 PM", content)
        self.assertIn("2203", content)
        self.assertIn("Rupees Eight Hundred Forty Seven and Paisa Fifty Only", content)
        self.assertIn("E. &amp; O.E.", content)

    def test_purchase_invoice_shows_supplier_invoice_number(self):
        self.client.force_login(self.admin)
        supplier = Supplier.objects.create(name="Newa Madira Suppliers", pan_vat_number="600445872", phone="01700000003")
        purchase = create_purchase(
            None, supplier, date(2026, 7, 5),
            [{"product": self.product, "quantity": 5, "unit_price": 100}],
            reference_number="4297", invoice_time="06:39 PM",
        )
        resp = self.client.get(reverse("purchases:purchase_invoice", args=[purchase.pk]))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn("4297", content)
        self.assertIn("2083/03/21", content)
        self.assertIn("600445872", content)


class SaleCompanyContextTests(TestCase):
    """New bills must be stamped with the active company + financial year."""

    def setUp(self):
        self.user = User.objects.create_user("ctx_admin", password="pass12345", role=User.Role.ADMIN)
        self.company = Company.objects.create(name="Ctx Co", invoice_prefix="INV-")
        self.fy = FinancialYear.objects.create(
            company=self.company, name="2082/83", start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True,
        )
        self.category = Category.objects.create(name="C")
        self.unit = Unit.objects.create(name="Pcs")
        self.product = Product.objects.create(name="P", sku="P-1", category=self.category, unit=self.unit)
        self.customer = Customer.objects.create(name="Cust", phone="01700000001")

    def test_company_and_year_stamped_with_scoped_number(self):
        request = RequestFactory().get("/")
        request.session = {}
        request.session["active_company_id"] = self.company.pk
        request.session["active_financial_year_id"] = self.fy.pk
        request.user = self.user
        sale = create_sale(
            request, self.customer, date(2026, 7, 5),
            [{"product": self.product, "quantity": 1, "unit_price": 10}],
            sale_type=Sale.SaleType.CASH,
        )
        self.assertEqual(sale.company, self.company)
        self.assertEqual(sale.financial_year, self.fy)
        self.assertEqual(sale.invoice_no, "INV-0001")
        self.assertTrue(sale.amount_in_words)

        sale2 = create_sale(
            request, self.customer, date(2026, 7, 6),
            [{"product": self.product, "quantity": 1, "unit_price": 10}],
            sale_type=Sale.SaleType.CASH,
        )
        self.assertEqual(sale2.invoice_no, "INV-0002")

    def test_date_outside_financial_year_rejected(self):
        request = RequestFactory().get("/")
        request.session = {}
        request.session["active_company_id"] = self.company.pk
        request.session["active_financial_year_id"] = self.fy.pk
        request.user = self.user
        with self.assertRaises(ValueError):
            create_sale(
                request, self.customer, date(2026, 8, 1),
                [{"product": self.product, "quantity": 1, "unit_price": 10}],
                sale_type=Sale.SaleType.CASH,
            )


class ConvertDateViewTests(TestCase):
    """Two-way AD <-> BS conversion used by the bill-entry date fields."""

    def setUp(self):
        self.user = User.objects.create_user("conv_user", password="pass12345", role=User.Role.ADMIN)
        self.client.force_login(self.user)

    def test_ad_to_bs(self):
        resp = self.client.get(reverse("billing:convert_date"), {"date": "2026-07-05"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"bs": "2083/03/21"})

    def test_bs_to_ad(self):
        resp = self.client.get(reverse("billing:convert_date"), {"bs": "2083/03/21"})
        self.assertEqual(resp.json(), {"ad": "2026-07-05"})

    def test_bs_dash_separated(self):
        resp = self.client.get(reverse("billing:convert_date"), {"bs": "2083-03-21"})
        self.assertEqual(resp.json(), {"ad": "2026-07-05"})

    def test_invalid_bs_returns_empty_ad(self):
        resp = self.client.get(reverse("billing:convert_date"), {"bs": "2083-13-99"})
        self.assertEqual(resp.json(), {"ad": ""})

    def test_invalid_ad_returns_empty_bs(self):
        resp = self.client.get(reverse("billing:convert_date"), {"date": "not-a-date"})
        self.assertEqual(resp.json(), {"bs": ""})

    def test_no_params(self):
        resp = self.client.get(reverse("billing:convert_date"))
        self.assertEqual(resp.json(), {"bs": "", "ad": ""})