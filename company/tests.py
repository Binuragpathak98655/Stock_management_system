from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Company, FinancialYear
from .nepali_calendar import (
    MONTH_LENGTHS,
    ad_to_bs,
    bs_to_ad,
    bs_to_str,
    format_bs,
    parse_bs_date,
    today_bs,
)
from .services import (
    get_active_company,
    get_active_financial_year,
    set_active_company,
    set_active_financial_year,
    validate_transaction_date,
)

User = get_user_model()


# ---------------------------------------------------------------------------
# BS <-> AD conversion
# ---------------------------------------------------------------------------

class NepaliCalendarTests(TestCase):
    def test_anchor_2000_bs(self):
        self.assertEqual(bs_to_ad(2000, 1, 1), date(1943, 4, 14))
        self.assertEqual(ad_to_bs(date(1943, 4, 14)), (2000, 1, 1))

    def test_known_new_year_anchors(self):
        anchors = [
            ((2081, 1, 1), date(2024, 4, 13)),
            ((2082, 1, 1), date(2025, 4, 14)),
            ((2083, 1, 1), date(2026, 4, 14)),
            ((2084, 1, 1), date(2027, 4, 14)),
        ]
        for bs, ad in anchors:
            self.assertEqual(bs_to_ad(*bs), ad)
            self.assertEqual(ad_to_bs(ad), bs)

    def test_fiscal_year_2082_83_boundaries(self):
        # FY 2082/83: Shrawan 1, 2082 (2025-07-17) to Ashadh end, 2083 (2026-07-16)
        self.assertEqual(bs_to_ad(2082, 4, 1), date(2025, 7, 17))
        self.assertEqual(bs_to_ad(2083, 3, 32), date(2026, 7, 16))
        self.assertEqual(bs_to_ad(2083, 4, 1), date(2026, 7, 17))

    def test_today_converts(self):
        # 2026-08-16 = Shrawan 31, 2083 (verified against the official calendar)
        self.assertEqual(ad_to_bs(date(2026, 8, 16)), (2083, 4, 31))
        self.assertEqual(bs_to_ad(2083, 4, 31), date(2026, 8, 16))

    def test_round_trip(self):
        samples = [
            date(2025, 1, 1),
            date(2025, 4, 13),
            date(2025, 7, 17),
            date(2026, 7, 16),
            date(2026, 8, 16),
            date(1990, 6, 1),
            date(1943, 4, 14),
        ]
        for ad in samples:
            bs = ad_to_bs(ad)
            self.assertEqual(bs_to_ad(*bs), ad)

    def test_month_length_sums(self):
        self.assertEqual(sum(MONTH_LENGTHS[2081]), 366)  # leap: 2082 New Year = 2025-04-14
        self.assertEqual(sum(MONTH_LENGTHS[2082]), 365)
        self.assertEqual(sum(MONTH_LENGTHS[2083]), 365)
        self.assertEqual(sum(MONTH_LENGTHS[2084]), 366)  # leap: 2085 New Year = 2028-04-13

    def test_invalid_dates_rejected(self):
        with self.assertRaises(ValueError):
            bs_to_ad(2083, 4, 32)  # Shrawan 2083 has 31 days
        with self.assertRaises(ValueError):
            bs_to_ad(2082, 13, 1)
        with self.assertRaises(ValueError):
            bs_to_ad(1900, 1, 1)
        with self.assertRaises(ValueError):
            ad_to_bs(date(1940, 1, 1))

    def test_parse_and_format(self):
        self.assertEqual(parse_bs_date("2082-04-01"), (2082, 4, 1))
        self.assertEqual(parse_bs_date("2082/04/01"), (2082, 4, 1))
        with self.assertRaises(ValueError):
            parse_bs_date("2083-04-32")
        self.assertEqual(bs_to_str(2082, 4, 1), "2082-04-01")
        self.assertEqual(format_bs((2082, 4, 1)), "1 Shrawan 2082")
        self.assertTrue(today_bs()[0] >= 2082)


# ---------------------------------------------------------------------------
# Company / FinancialYear models
# ---------------------------------------------------------------------------

class CompanyModelTests(TestCase):
    def test_create_company(self):
        company = Company.objects.create(name="ABC Traders", pan_vat="123456789")
        self.assertEqual(str(company), "ABC Traders")
        self.assertTrue(company.is_active)
        self.assertFalse(company.is_default)

    def test_only_one_default_company(self):
        c1 = Company.objects.create(name="One", is_default=True)
        c2 = Company.objects.create(name="Two", is_default=True)
        c1.refresh_from_db()
        self.assertFalse(c1.is_default)
        self.assertTrue(c2.is_default)


class FinancialYearModelTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="ABC Traders")

    def test_bs_fields_auto_computed(self):
        year = FinancialYear.objects.create(
            company=self.company,
            name="2082/83",
            start_date=date(2025, 7, 17),
            end_date=date(2026, 7, 16),
        )
        self.assertEqual(year.start_date_bs, "2082-04-01")
        self.assertEqual(year.end_date_bs, "2083-03-32")

    def test_one_active_year_per_company(self):
        y1 = FinancialYear.objects.create(
            company=self.company, name="2081/82", start_date=date(2024, 7, 16), end_date=date(2025, 7, 16), is_active=True
        )
        y2 = FinancialYear.objects.create(
            company=self.company, name="2082/83", start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True
        )
        y1.refresh_from_db()
        self.assertFalse(y1.is_active)
        self.assertTrue(y2.is_active)

    def test_active_year_per_company_independent(self):
        other = Company.objects.create(name="Other Ltd")
        y1 = FinancialYear.objects.create(
            company=self.company, name="2082/83", start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True
        )
        y2 = FinancialYear.objects.create(
            company=other, name="2082/83", start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True
        )
        self.assertTrue(y1.is_active)
        self.assertTrue(y2.is_active)

    def test_contains(self):
        year = FinancialYear.objects.create(
            company=self.company,
            name="2082/83",
            start_date=date(2025, 7, 17),
            end_date=date(2026, 7, 16),
            is_active=True,
        )
        self.assertTrue(year.contains(date(2025, 7, 17)))
        self.assertTrue(year.contains(date(2026, 7, 16)))
        self.assertFalse(year.contains(date(2025, 7, 16)))
        self.assertTrue(year.is_open)
        year.is_closed = True
        self.assertFalse(year.is_open)


# ---------------------------------------------------------------------------
# Transaction date validation
# ---------------------------------------------------------------------------

class DateValidationTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="ABC Traders")
        self.year = FinancialYear.objects.create(
            company=self.company,
            name="2082/83",
            start_date=date(2025, 7, 17),
            end_date=date(2026, 7, 16),
            is_active=True,
        )

    def test_no_financial_year_is_noop(self):
        # Bootstrap/legacy mode: nothing configured, nothing rejected.
        validate_transaction_date(date(2020, 1, 1))

    def test_date_inside_active_year_passes(self):
        validate_transaction_date(date(2025, 12, 25), financial_year=self.year)

    def test_date_outside_active_year_rejected(self):
        with self.assertRaises(ValueError):
            validate_transaction_date(date(2024, 1, 1), financial_year=self.year)
        with self.assertRaises(ValueError):
            validate_transaction_date(date(2027, 1, 1), financial_year=self.year)

    def test_closed_year_rejects_all_dates(self):
        self.year.is_closed = True
        self.year.save()
        with self.assertRaises(ValueError):
            validate_transaction_date(date(2025, 12, 25), financial_year=self.year)

    def test_closed_year_in_other_company_does_not_block(self):
        # A closed year in one company must never leak into another company's
        # validation (regression: implicit re-resolution picked the wrong
        # company and rejected valid transactions).
        other = Company.objects.create(name="Other Firm")
        FinancialYear.objects.create(
            company=other,
            name="2083/84",
            start_date=date(2026, 7, 17),
            end_date=date(2027, 7, 16),
            is_active=True,
            is_closed=True,
        )
        validate_transaction_date(date(2025, 12, 25), financial_year=self.year)

    def test_validation_with_explicit_year(self):
        with self.assertRaises(ValueError):
            validate_transaction_date(date(2024, 1, 1), financial_year=self.year)


# ---------------------------------------------------------------------------
# Active context resolution
# ---------------------------------------------------------------------------

class ActiveContextTests(TestCase):
    def setUp(self):
        from django.test import RequestFactory

        self.factory = RequestFactory()
        self.company = Company.objects.create(name="ABC Traders")
        self.other = Company.objects.create(name="Other Ltd")
        self.year = FinancialYear.objects.create(
            company=self.company,
            name="2082/83",
            start_date=date(2025, 7, 17),
            end_date=date(2026, 7, 16),
            is_active=True,
        )
        self.user = User.objects.create_user("ctx", password="pass12345", role=User.Role.ADMIN)
        self.client.force_login(self.user)

    def make_request(self):
        request = self.factory.get("/")
        request.user = self.user
        request.session = self.client.session
        return request

    def test_default_company_is_first_active(self):
        self.assertEqual(get_active_company(), self.company)

    def test_session_company_used(self):
        session = self.client.session
        session["active_company_id"] = self.other.pk
        session.save()
        self.assertEqual(get_active_company(self.make_request()), self.other)

    def test_session_financial_year_used(self):
        y2 = FinancialYear.objects.create(
            company=self.other, name="2082/83", start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True
        )
        session = self.client.session
        session["active_company_id"] = self.other.pk
        session["active_financial_year_id"] = y2.pk
        session.save()
        self.assertEqual(get_active_financial_year(self.make_request()), y2)

    def test_set_active_company_resets_year(self):
        request = self.make_request()
        set_active_company(request, self.other)
        self.assertEqual(request.session["active_company_id"], self.other.pk)
        self.assertNotIn("active_financial_year_id", request.session)

    def test_set_active_financial_year(self):
        request = self.make_request()
        set_active_financial_year(request, self.year)
        self.assertEqual(request.session["active_financial_year_id"], self.year.pk)
        self.assertEqual(request.session["active_company_id"], self.company.pk)


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

class CompanyViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin_t", password="pass12345", role=User.Role.ADMIN)
        self.staff = User.objects.create_user("staff_t", password="pass12345", role=User.Role.STAFF)
        self.company = Company.objects.create(name="ABC Traders")

    def test_company_list_requires_admin(self):
        self.client.force_login(self.staff)
        resp = self.client.get(reverse("company:company_list"))
        self.assertRedirects(resp, reverse("dashboard"))

    def test_company_list_admin(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("company:company_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ABC Traders")

    def test_company_members_page(self):
        from .models import CompanyMembership

        CompanyMembership.objects.create(user=self.admin, company=self.company, role=CompanyMembership.Role.OWNER)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("company:company_members", args=[self.company.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "admin_t")
        self.assertContains(resp, "Owner")

    def test_company_members_requires_admin(self):
        self.client.force_login(self.staff)
        resp = self.client.get(reverse("company:company_members", args=[self.company.pk]))
        self.assertRedirects(resp, reverse("dashboard"))

    def test_company_create(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("company:company_create"),
            {"name": "New Co", "short_name": "NC", "pan_vat": "111", "is_active": "on"},
        )
        company = Company.objects.get(name="New Co")
        self.assertRedirects(resp, f"{reverse('company:financial_year_create')}?company={company.pk}")
        self.assertEqual(self.client.session["active_company_id"], company.pk)

    def test_company_edit(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("company:company_edit", args=[self.company.pk]),
            {"name": "Renamed Co", "short_name": "RC", "is_active": "on", "is_default": "on"},
        )
        self.assertRedirects(resp, reverse("company:company_list"))
        self.company.refresh_from_db()
        self.assertEqual(self.company.name, "Renamed Co")
        self.assertTrue(self.company.is_default)

    def test_financial_year_create_from_bs_dates(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("company:financial_year_create"),
            {
                "company": self.company.pk,
                "name": "2082/83",
                "start_date_bs_input": "2082-04-01",
                "end_date_bs_input": "2083-03-32",
                "is_active": "on",
            },
        )
        self.assertRedirects(resp, reverse("company:financial_year_list"))
        year = FinancialYear.objects.get(name="2082/83")
        self.assertEqual(year.start_date, date(2025, 7, 17))
        self.assertEqual(year.end_date, date(2026, 7, 16))
        self.assertTrue(year.is_active)

    def test_financial_year_create_rejects_invalid_bs_date(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("company:financial_year_create"),
            {
                "company": self.company.pk,
                "name": "Bad",
                "start_date_bs_input": "2083-04-32",
                "end_date_bs_input": "2084-03-31",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(FinancialYear.objects.filter(name="Bad").exists())

    def test_financial_year_close(self):
        self.client.force_login(self.admin)
        year = FinancialYear.objects.create(
            company=self.company, name="2082/83", start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True
        )
        resp = self.client.post(reverse("company:financial_year_close", args=[year.pk]))
        self.assertRedirects(resp, reverse("company:financial_year_list"))
        year.refresh_from_db()
        self.assertTrue(year.is_closed)
        self.assertIsNotNone(year.closed_at)

    def test_switch_company(self):
        other = Company.objects.create(name="Other Ltd")
        self.client.force_login(self.staff)
        resp = self.client.post(reverse("company:switch_company"), {"company_id": other.pk})
        self.assertEqual(self.client.session["active_company_id"], other.pk)
        self.assertRedirects(resp, reverse("dashboard"))

    def test_dashboard_renders_with_context(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)


# ---------------------------------------------------------------------------
# Integration: purchases/sales respect the active financial year
# ---------------------------------------------------------------------------

class IntegrationValidationTests(TestCase):
    def setUp(self):
        from inventory.models import StockTransaction
        from products.models import Brand, Category, Product, Unit
        from purchases.services import create_purchase
        from suppliers.models import Supplier

        self.category = Category.objects.create(name="Electronics")
        self.unit = Unit.objects.create(name="Piece", short_name="pcs")
        self.brand = Brand.objects.create(name="ACME")
        self.product = Product.objects.create(
            name="Laptop",
            sku="LAP-T",
            category=self.category,
            unit=self.unit,
            brand=self.brand,
            purchase_price=50000,
            selling_price=60000,
            min_stock=5,
            opening_stock=10,
        )
        StockTransaction.objects.create(
            product=self.product,
            transaction_type=StockTransaction.OPENING,
            quantity=10,
            unit_cost=50000,
note="Opening",
        )
        self.supplier = Supplier.objects.create(name="ABC Suppliers")
        self.company = Company.objects.create(name="ABC Traders", is_default=True)
        self.year = FinancialYear.objects.create(
            company=self.company,
            name="2082/83",
            start_date=date(2025, 7, 17),
            end_date=date(2026, 7, 16),
            is_active=True,
        )
        self.user = User.objects.create_user("acc_t", password="pass12345", role=User.Role.ACCOUNTANT)
        self.client.force_login(self.user)

    def _items(self):
        return [{"product": self.product, "quantity": 5, "unit_price": 50000, "vat_rate": 13}]

    def test_purchase_creation_outside_fy_rejected(self):
        from purchases.services import create_purchase

        with self.assertRaises(ValueError):
            create_purchase(None, self.supplier, date(2024, 6, 1), self._items())

    def test_purchase_creation_inside_fy_allowed(self):
        from purchases.models import Purchase
        from purchases.services import create_purchase

        purchase = create_purchase(None, self.supplier, date(2025, 12, 1), self._items())
        self.assertEqual(purchase.status, Purchase.Status.DRAFT)

    def test_posting_blocked_after_year_closed(self):
        from purchases.models import Purchase
        from purchases.services import create_purchase, post_purchase

        purchase = create_purchase(None, self.supplier, date(2025, 12, 1), self._items())
        self.year.is_closed = True
        self.year.save(update_fields=["is_closed"])
        with self.assertRaises(ValueError):
            post_purchase(purchase, created_by=self.user)

    def test_sale_creation_outside_fy_rejected(self):
        from customers.models import Customer
        from sales.services import create_sale

        customer = Customer.objects.create(name="Ram", opening_balance=0, credit_limit=0)
        with self.assertRaises(ValueError):
            create_sale(None, customer, date(2024, 6, 1), self._items(), sale_type="CASH")

    def test_expense_creation_blocked_via_view(self):
        resp = self.client.post(
            reverse("payments:expense_create"),
            {"title": "Rent", "amount": "1000", "expense_date": "2024-06-01", "payment_method": "CASH"},
        )
        self.assertEqual(resp.status_code, 200)
        from payments.models import Expense

        self.assertFalse(Expense.objects.exists())

# ---------------------------------------------------------------------------
# Tally-style company selection workflow
# ---------------------------------------------------------------------------

class CompanySelectionWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("select_user", password="pass12345", role=User.Role.ACCOUNTANT)
        self.company = Company.objects.create(name="ABC Traders", address="Bharatpur, Chitwan", pan_vat="300637650")
        self.other = Company.objects.create(name="XYZ Enterprises", address="Kathmandu", is_active=False)
        self.year = FinancialYear.objects.create(
            company=self.company, name="2083/84",
            start_date=date(2026, 7, 17), end_date=date(2027, 7, 16), is_active=True,
        )
        from .models import CompanyMembership

        CompanyMembership.objects.create(user=self.user, company=self.company, role=CompanyMembership.Role.OWNER)

    def test_select_lists_only_active_companies_with_fy(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("company:select"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ABC Traders")
        self.assertContains(resp, "Bharatpur, Chitwan")
        self.assertContains(resp, "FY: 2083/84")
        self.assertNotContains(resp, "XYZ Enterprises")

    def test_select_shows_create_new_company_card(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("company:select"))
        self.assertContains(resp, "Create New Company")

    def test_open_sets_active_company_and_fy(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("company:open", args=[self.company.pk]))
        self.assertRedirects(resp, reverse("dashboard"))
        self.assertEqual(self.client.session["active_company_id"], self.company.pk)
        self.assertEqual(self.client.session["active_financial_year_id"], self.year.pk)

    def test_open_falls_back_to_latest_year(self):
        self.year.is_active = False
        self.year.save(update_fields=["is_active"])
        self.client.force_login(self.user)
        self.client.get(reverse("company:open", args=[self.company.pk]))
        self.assertEqual(self.client.session["active_financial_year_id"], self.year.pk)

    def test_open_inactive_company_404(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("company:open", args=[self.other.pk]))
        self.assertEqual(resp.status_code, 404)

    def test_login_redirects_to_company_selection(self):
        resp = self.client.post(
            reverse("accounts:login"),
            {"username": "select_user", "password": "pass12345"},
        )
        self.assertRedirects(resp, reverse("company:select"))

    def test_create_company_wizard_opens_company_then_fy(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("company:company_create"),
            {"name": "Brand New Co", "short_name": "BNC", "address": "Pokhara", "is_active": "on"},
        )
        company = Company.objects.get(name="Brand New Co")
        self.assertRedirects(resp, f"{reverse('company:financial_year_create')}?company={company.pk}")
        self.assertEqual(self.client.session["active_company_id"], company.pk)

        resp = self.client.post(
            reverse("company:financial_year_create"),
            {
                "company": company.pk,
                "name": "2083/84",
                "start_date_bs_input": "2083-04-01",
                "end_date_bs_input": "2084-03-31",
                "is_active": "on",
            },
        )
        self.assertRedirects(resp, reverse("dashboard"))
        year = FinancialYear.objects.get(company=company, name="2083/84")
        self.assertEqual(self.client.session["active_financial_year_id"], year.pk)

    def test_financial_year_form_prefills_wizard_company(self):
        self.client.force_login(self.user)
        resp = self.client.get(f"{reverse('company:financial_year_create')}?company={self.company.pk}")
        self.assertEqual(resp.context["form"].initial.get("company"), self.company)

    def test_dashboard_scoped_to_active_company(self):
        from decimal import Decimal

        from customers.models import Customer
        from sales.models import Sale

        customer = Customer.objects.create(name="Ram", phone="01700000001", opening_balance=0, credit_limit=0)
        Sale.objects.create(
            invoice_no="SAL-A", customer=customer, sale_date=date.today(),
            company=self.company, status=Sale.Status.POSTED, subtotal=100, taxable_amount=100,
            grand_total=100, paid_amount=100,
        )
        other_company = Company.objects.create(name="Other Co", address="Lalitpur")
        Sale.objects.create(
            invoice_no="SAL-B", customer=customer, sale_date=date.today(),
            company=other_company, status=Sale.Status.POSTED, subtotal=500, taxable_amount=500,
grand_total=500, paid_amount=500,
        )
        self.client.force_login(self.user)
        self.client.get(reverse("company:open", args=[self.company.pk]))
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.context["today_sales_total"], Decimal("100"))


class DashboardWithoutCompanyTests(TestCase):
    """With no company in the database, the dashboard stays unscoped."""

    def setUp(self):
        self.user = User.objects.create_user("nocomp_user", password="pass12345", role=User.Role.ACCOUNTANT)

    def test_dashboard_shows_all_when_no_company(self):
        from decimal import Decimal

        from customers.models import Customer
        from sales.models import Sale

        customer = Customer.objects.create(name="Ram", phone="01700000001", opening_balance=0, credit_limit=0)
        Sale.objects.create(
            invoice_no="SAL-X", customer=customer, sale_date=date.today(),
            status=Sale.Status.POSTED, subtotal=100, taxable_amount=100,
            grand_total=100, paid_amount=100,
        )
        self.client.force_login(self.user)
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.context["today_sales_total"], Decimal("100"))


# ---------------------------------------------------------------------------
# Multi-company security: membership enforcement (spec: cross-company access
# must be rejected at every entry point)
# ---------------------------------------------------------------------------

class CompanySecurityTests(TestCase):
    def setUp(self):
        from .models import CompanyMembership

        self.user_a = User.objects.create_user("member_a", password="pass12345", role=User.Role.ACCOUNTANT)
        self.user_b = User.objects.create_user("member_b", password="pass12345", role=User.Role.ACCOUNTANT)
        self.company_a = Company.objects.create(name="Alpha Ltd")
        self.company_b = Company.objects.create(name="Beta Ltd")
        self.year_a = FinancialYear.objects.create(
            company=self.company_a, name="2082/83",
            start_date=date(2025, 7, 17), end_date=date(2026, 7, 16), is_active=True,
        )
        CompanyMembership.objects.create(user=self.user_a, company=self.company_a, role=CompanyMembership.Role.OWNER)
        CompanyMembership.objects.create(user=self.user_b, company=self.company_b, role=CompanyMembership.Role.OWNER)

    def test_cannot_open_company_without_membership(self):
        self.client.force_login(self.user_a)
        resp = self.client.get(reverse("company:open", args=[self.company_b.pk]))
        self.assertRedirects(resp, reverse("company:select"))
        self.assertNotIn("active_company_id", self.client.session)

    def test_switch_company_requires_membership(self):
        self.client.force_login(self.user_a)
        self.client.get(reverse("company:open", args=[self.company_a.pk]))
        resp = self.client.post(reverse("company:switch_company"), {"company_id": self.company_b.pk})
        self.assertEqual(self.client.session["active_company_id"], self.company_a.pk)
        self.assertRedirects(resp, reverse("dashboard"))

    def test_select_screen_hides_foreign_companies(self):
        self.client.force_login(self.user_a)
        resp = self.client.get(reverse("company:select"))
        self.assertContains(resp, "Alpha Ltd")
        self.assertNotContains(resp, "Beta Ltd")

    def test_foreign_session_company_ignored(self):
        from django.test import RequestFactory

        from .services import get_active_company

        factory = RequestFactory()
        request = factory.get("/")
        request.user = self.user_a
        request.session = self.client.session
        request.session["active_company_id"] = self.company_b.pk
        request.session.save()
        company = get_active_company(request)
        self.assertNotEqual(company, self.company_b)
        self.assertEqual(company, self.company_a)  # auto-opens the user's single membership

    def test_close_company_clears_context_but_keeps_login(self):
        self.client.force_login(self.user_a)
        self.client.get(reverse("company:open", args=[self.company_a.pk]))
        self.assertIn("active_company_id", self.client.session)
        resp = self.client.post(reverse("company:close_company"))
        self.assertRedirects(resp, reverse("company:select"))
        self.assertNotIn("active_company_id", self.client.session)
        self.assertIn("_auth_user_id", self.client.session)

    def test_middleware_redirects_when_no_company_selected(self):
        from .models import CompanyMembership

        # A user with MORE than one membership and nothing selected must be
        # sent to the company selection screen (no arbitrary auto-open).
        third = Company.objects.create(name="Gamma Ltd")
        CompanyMembership.objects.create(user=self.user_a, company=third, role=CompanyMembership.Role.STAFF)
        self.client.force_login(self.user_a)
        resp = self.client.get(reverse("dashboard"))
        self.assertRedirects(resp, reverse("company:select"))

    def test_cross_company_data_invisible(self):
        from products.models import Brand, Category, Product, Unit

        self.client.force_login(self.user_a)
        cat = Category.objects.create(name="Electronics", company=self.company_a)
        unit = Unit.objects.create(name="Piece", company=self.company_a)
        Product.objects.create(
            name="Alpha Product", sku="A-1", category=cat, unit=unit, company=self.company_a
        )
        cat_b = Category.objects.create(name="Electronics", company=self.company_b)
        Product.objects.create(
            name="Beta Product", sku="B-1", category=cat_b, unit=unit, company=self.company_b
        )
        self.client.get(reverse("company:open", args=[self.company_a.pk]))
        resp = self.client.get(reverse("products:product_list"))
        self.assertContains(resp, "Alpha Product")
        self.assertNotContains(resp, "Beta Product")

    def test_cross_company_detail_404(self):
        from products.models import Brand, Category, Product, Unit

        self.client.force_login(self.user_a)
        cat = Category.objects.create(name="Electronics", company=self.company_b)
        unit = Unit.objects.create(name="Piece", company=self.company_b)
        product = Product.objects.create(
            name="Beta Product", sku="B-1", category=cat, unit=unit, company=self.company_b
        )
        self.client.get(reverse("company:open", args=[self.company_a.pk]))
        resp = self.client.get(reverse("products:product_edit", args=[product.pk]))
        self.assertEqual(resp.status_code, 404)


# ---------------------------------------------------------------------------
# Multi-company isolation acceptance test (spec: full end-to-end isolation)
# ---------------------------------------------------------------------------

class MultiCompanyIsolationTests(TestCase):
    """Two companies with identical SKUs, codes and invoice numbers must live
    side by side without leaking into each other's data or numbers."""

    def setUp(self):
        from django.test import RequestFactory

        from .models import CompanyMembership

        self.factory = RequestFactory()
        self.user = User.objects.create_user("iso_user", password="pass12345", role=User.Role.ADMIN)
        self.company_a = Company.objects.create(name="Alpha Ltd")
        self.company_b = Company.objects.create(name="Beta Ltd")
        for company in (self.company_a, self.company_b):
            FinancialYear.objects.create(
                company=company, name="2083/84",
                start_date=date(2026, 7, 17), end_date=date(2027, 7, 16), is_active=True,
            )
            CompanyMembership.objects.create(user=self.user, company=company, role=CompanyMembership.Role.OWNER)

    def make_request(self, company):
        request = self.factory.get("/")
        request.user = self.user
        request.session = self.client.session
        request.session["active_company_id"] = company.pk
        request.session.save()
        return request

    def _setup_company(self, company, prefix):
        from products.models import Brand, Category, Product, Unit

        cat = Category.objects.create(name="Electronics", company=company)
        unit = Unit.objects.create(name="Piece", short_name="pcs", company=company)
        brand = Brand.objects.create(name="ACME", company=company)
        product = Product.objects.create(
            name=f"{prefix} Laptop", sku="LAP-100", category=cat, unit=unit, brand=brand,
            purchase_price=50000, selling_price=60000, company=company,
        )
        from customers.models import Customer
        from suppliers.models import Supplier

        supplier = Supplier.objects.create(name="Common Suppliers", company=company)
        customer = Customer.objects.create(
            name="Common Customer", phone="01700000001", opening_balance=0, credit_limit=0, company=company
        )
        return product, supplier, customer

    def test_identical_codes_allowed_per_company(self):
        from customers.models import Customer
        from products.models import Product
        from suppliers.models import Supplier

        pa, sa, ca = self._setup_company(self.company_a, "A")
        pb, sb, cb = self._setup_company(self.company_b, "B")
        self.assertEqual(Product.objects.filter(sku="LAP-100").count(), 2)
        self.assertEqual(pa.company, self.company_a)
        self.assertEqual(pb.company, self.company_b)
        # generated codes are independent per company
        self.assertEqual(Supplier.objects.get(company=self.company_a).supplier_code, "SUP-0001")
        self.assertEqual(Supplier.objects.get(company=self.company_b).supplier_code, "SUP-0001")
        self.assertEqual(Customer.objects.get(company=self.company_a).customer_code, "CUS-0001")
        self.assertEqual(Customer.objects.get(company=self.company_b).customer_code, "CUS-0001")

    def test_invoice_numbers_independent_per_company(self):
        from purchases.models import Purchase
        from purchases.services import create_purchase
        from sales.models import Sale
        from sales.services import create_sale

        pa, sa, ca = self._setup_company(self.company_a, "A")
        pb, sb, cb = self._setup_company(self.company_b, "B")
        items = lambda product: [{"product": product, "quantity": 1, "unit_price": 50000, "vat_rate": 13}]
        for company, product, supplier, customer in (
            (self.company_a, pa, sa, ca),
            (self.company_b, pb, sb, cb),
        ):
            purchase = create_purchase(
                self.make_request(company), supplier, date(2026, 12, 1), items(product)
            )
            self.assertEqual(purchase.company, company)
            self.assertEqual(purchase.invoice_no, "PUR-0001")
            sale = create_sale(
                self.make_request(company), customer, date(2026, 12, 2), items(product), sale_type="CASH"
            )
            self.assertEqual(sale.company, company)
            self.assertEqual(sale.invoice_no, "SAL-0001")
        self.assertEqual(Purchase.objects.filter(invoice_no="PUR-0001").count(), 2)
        self.assertEqual(Sale.objects.filter(invoice_no="SAL-0001").count(), 2)

    def test_stock_ledger_isolated_per_company(self):
        from inventory.models import StockTransaction

        pa, sa, ca = self._setup_company(self.company_a, "A")
        pb, sb, cb = self._setup_company(self.company_b, "B")
        for company, product in ((self.company_a, pa), (self.company_b, pb)):
            from inventory.services import create_opening_stock

            create_opening_stock(product, 10)
        self.assertEqual(StockTransaction.objects.filter(company=self.company_a).count(), 1)
        self.assertEqual(StockTransaction.objects.filter(company=self.company_b).count(), 1)
        self.assertEqual(pa.current_stock, 10)
        self.assertEqual(pb.current_stock, 10)

    def test_sale_return_stamped_with_company(self):
        from inventory.models import StockTransaction
        from inventory.services import create_opening_stock
        from sales.services import create_sale, create_sale_return, post_sale

        pa, sa, ca = self._setup_company(self.company_a, "A")
        create_opening_stock(pa, 10)
        sale = create_sale(
            self.make_request(self.company_a), ca, date(2026, 12, 2),
            [{"product": pa, "quantity": 2, "unit_price": 50000, "vat_rate": 13}], sale_type="CASH",
        )
        post_sale(sale, created_by=self.user)
        ret = create_sale_return(sale, pa, 1, "Damaged", created_by=self.user)
        self.assertEqual(ret.company, self.company_a)
        self.assertEqual(
            StockTransaction.objects.get(transaction_type=StockTransaction.SALE_RETURN).company, self.company_a
        )

    def test_dashboard_totals_isolated(self):
        from decimal import Decimal

        from inventory.services import create_opening_stock
        from sales.services import create_sale, post_sale

        pa, sa, ca = self._setup_company(self.company_a, "A")
        pb, sb, cb = self._setup_company(self.company_b, "B")
        create_opening_stock(pa, 10)
        create_opening_stock(pb, 10)
        sale_a = create_sale(
            self.make_request(self.company_a), ca, date.today(),
            [{"product": pa, "quantity": 1, "unit_price": 50000, "vat_rate": 13}], sale_type="CASH",
        )
        post_sale(sale_a, created_by=self.user)
        sale_b = create_sale(
            self.make_request(self.company_b), cb, date.today(),
            [{"product": pb, "quantity": 2, "unit_price": 50000, "vat_rate": 13}], sale_type="CASH",
        )
        post_sale(sale_b, created_by=self.user)
        self.client.force_login(self.user)
        self.client.get(reverse("company:open", args=[self.company_a.pk]))
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.context["today_sales_total"], Decimal("56500.00"))
        self.client.get(reverse("company:open", args=[self.company_b.pk]))
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.context["today_sales_total"], Decimal("113000.00"))


# ---------------------------------------------------------------------------
# Management command: assign existing data to a company
# ---------------------------------------------------------------------------

class AssignExistingDataCommandTests(TestCase):
    def test_command_moves_default_company_rows(self):
        from io import StringIO

        from django.core.management import call_command

        from company.services import get_default_company
        from products.models import Category

        target = Company.objects.create(name="Real Business")
        category = Category.objects.create(name="Electronics")  # FK default -> default company
        self.assertEqual(category.company, get_default_company())
        out = StringIO()
        call_command("assign_existing_data_to_company", "--company-id", target.pk, stdout=out)
        category.refresh_from_db()
        self.assertEqual(category.company, target)
        self.assertIn("moved 1 row", out.getvalue())

    def test_command_is_idempotent(self):
        from io import StringIO

        from django.core.management import call_command

        from products.models import Category

        target = Company.objects.create(name="Real Business")
        category = Category.objects.create(name="Electronics")
        call_command("assign_existing_data_to_company", "--company-id", target.pk, stdout=StringIO())
        out = StringIO()
        call_command("assign_existing_data_to_company", "--company-id", target.pk, stdout=out)
        category.refresh_from_db()
        self.assertEqual(category.company, target)
        self.assertNotIn("moved", out.getvalue())

    def test_command_requires_valid_company(self):
        from django.core.management import CommandError, call_command

        with self.assertRaises(CommandError):
            call_command("assign_existing_data_to_company", "--company-id", 99999)
