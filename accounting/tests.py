"""Double-entry engine + integration tests.

Covers the mandatory acceptance scenario (ABC Traders, FY 2082/83):
opening capital, credit purchase with VAT, credit sale with COGS,
customer payment, trial balance, VAT payable and the balance-sheet
identity Assets = Liabilities + Equity.
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounting.models import AccountGroup, LedgerAccount, Voucher, VoucherEntry
from accounting.services import (
    add_voucher_entry,
    cancel_voucher,
    create_voucher,
    ensure_chart_of_accounts,
    get_customer_ledger,
    get_ledger_balance,
    get_supplier_ledger,
    get_trial_balance,
    post_voucher,
)
from company.models import Company, FinancialYear
from customers.models import Customer
from products.models import Brand, Category, Product, Unit
from purchases.models import Purchase, PurchaseItem
from sales.models import Sale, SaleItem
from suppliers.models import Supplier

User = get_user_model()


class AccountingBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="acc", password="pass12345", role=User.Role.ADMIN)
        self.company = Company.objects.create(name="ABC Traders", is_active=True)
        self.fy = FinancialYear.objects.create(
            company=self.company,
            name="2082/83",
            start_date=date(2025, 7, 17),
            end_date=date(2026, 7, 16),
            is_active=True,
        )
        ensure_chart_of_accounts(self.company)
        self.capital = LedgerAccount.objects.get(company=self.company, code="3001")

        self.customer = Customer.objects.create(company=self.company, name="Krishna Stores", phone="9800000001")
        self.supplier = Supplier.objects.create(company=self.company, name="Kathmandu Wholesale", phone="9800000002")
        self.unit = Unit.objects.create(company=self.company, name="Piece", short_name="pcs")
        self.category = Category.objects.create(company=self.company, name="General")
        self.product = Product.objects.create(
            company=self.company, name="Test Product", sku="TP-0001", category=self.category, unit=self.unit,
            purchase_price=Decimal("100000"), selling_price=Decimal("150000"),
        )

    def ledger(self, code):
        return LedgerAccount.objects.get(company=self.company, code=code)

    def balance(self, code):
        return get_ledger_balance(self.ledger(code))["net"]

    def create_opening_voucher(self):
        """Spec: opening capital 500,000 -> DR Cash, CR Capital."""
        return create_voucher(
            self.company, self.fy, Voucher.JOURNAL, date(2025, 7, 17),
            narration="Opening balance",
            created_by=self.user,
            entries=[
                {"ledger_account": self.ledger("1001"), "debit": "500000"},
                {"ledger_account": self.ledger("3001"), "credit": "500000"},
            ],
        )

    def create_purchase(self, taxable="100000", vat="13000", paid=0):
        p = Purchase.objects.create(
            company=self.company,
            financial_year=self.fy,
            invoice_no="PUR-0001",
            supplier=self.supplier,
            purchase_date=date(2025, 8, 1),
            status=Purchase.Status.POSTED,
            subtotal=taxable,
            taxable_amount=taxable,
            tax=vat,
            grand_total=str(Decimal(taxable) + Decimal(vat)),
            paid_amount=paid,
        )
        PurchaseItem.objects.create(
            purchase=p, product=self.product,
            quantity=1, unit_price=taxable, taxable_amount=taxable, vat_amount=vat,
            vat_rate=Decimal("13"),
            line_total=str(Decimal(taxable) + Decimal(vat)),
        )
        return p

    def create_sale(self, taxable="150000", vat="19500", cogs="100000"):
        s = Sale.objects.create(
            company=self.company,
            financial_year=self.fy,
            invoice_no="SAL-0001",
            customer=self.customer,
            sale_date=date(2025, 9, 1),
            status=Sale.Status.POSTED,
            sale_type=Sale.SaleType.CREDIT,
            subtotal=taxable,
            taxable_amount=taxable,
            tax=vat,
            grand_total=str(Decimal(taxable) + Decimal(vat)),
        )
        SaleItem.objects.create(
            sale=s, product=None if not hasattr(self, "product") else self.product,
            quantity=1, unit_price=taxable, unit_cost=cogs, taxable_amount=taxable,
            vat_amount=vat, line_total=str(Decimal(taxable) + Decimal(vat)),
        )
        return s


class ChartOfAccountsTests(AccountingBase):
    def test_chart_seeded_idempotently(self):
        ensure_chart_of_accounts(self.company)
        ensure_chart_of_accounts(self.company)
        self.assertEqual(AccountGroup.objects.filter(company=self.company).count(), 11)
        self.assertEqual(LedgerAccount.objects.filter(company=self.company, is_system=True).count(), 21)

    def test_customer_supplier_ledgers_created(self):
        from accounting.services import get_customer_ledger, get_supplier_ledger

        cl = get_customer_ledger(self.customer)
        sl = get_supplier_ledger(self.supplier)
        self.assertTrue(cl.is_customer_ledger)
        self.assertTrue(sl.is_supplier_ledger)
        self.customer.refresh_from_db()
        self.supplier.refresh_from_db()
        self.assertEqual(self.customer.accounting_ledger, cl)
        self.assertEqual(self.supplier.accounting_ledger, sl)


class VoucherEngineTests(AccountingBase):
    def test_balanced_voucher_posts(self):
        voucher = create_voucher(
            self.company, self.fy, Voucher.JOURNAL, date(2025, 8, 1), narration="Test",
            created_by=self.user,
            entries=[
                {"ledger_account": self.ledger("1001"), "debit": "100"},
                {"ledger_account": self.ledger("4003"), "credit": "100"},
            ],
        )
        post_voucher(voucher, created_by=self.user)
        voucher.refresh_from_db()
        self.assertEqual(voucher.status, Voucher.POSTED)

    def test_unbalanced_voucher_rejected(self):
        voucher = create_voucher(
            self.company, self.fy, Voucher.JOURNAL, date(2025, 8, 1),
            entries=[
                {"ledger_account": self.ledger("1001"), "debit": "100"},
                {"ledger_account": self.ledger("4003"), "credit": "99"},
            ],
        )
        with self.assertRaises(ValueError):
            post_voucher(voucher)

    def test_entry_cannot_have_both_sides(self):
        voucher = create_voucher(self.company, self.fy, Voucher.JOURNAL, date(2025, 8, 1))
        with self.assertRaises(ValueError):
            add_voucher_entry(voucher, self.ledger("1001"), "5", "5")

    def test_double_side_db_constraint(self):
        from django.db import IntegrityError

        voucher = create_voucher(self.company, self.fy, Voucher.JOURNAL, date(2025, 8, 1))
        with self.assertRaises(IntegrityError):
            VoucherEntry.objects.create(voucher=voucher, ledger_account=self.ledger("1001"), debit=5, credit=5)

    def test_cancelled_voucher_excluded_from_balance(self):
        voucher = create_voucher(
            self.company, self.fy, Voucher.JOURNAL, date(2025, 8, 1),
            entries=[
                {"ledger_account": self.ledger("1001"), "debit": "100"},
                {"ledger_account": self.ledger("4003"), "credit": "100"},
            ],
        )
        post_voucher(voucher, created_by=self.user)
        self.assertEqual(self.balance("1001"), Decimal("100"))
        cancel_voucher(voucher, created_by=self.user)
        self.assertEqual(self.balance("1001"), Decimal("0"))

    def test_closed_financial_year_rejects_posting(self):
        self.fy.is_closed = True
        self.fy.save(update_fields=["is_closed"])
        voucher = create_voucher(
            self.company, self.fy, Voucher.JOURNAL, date(2025, 8, 1),
            entries=[
                {"ledger_account": self.ledger("1001"), "debit": "100"},
                {"ledger_account": self.ledger("4003"), "credit": "100"},
            ],
        )
        with self.assertRaises(ValueError):
            post_voucher(voucher)

    def test_outside_financial_year_rejected(self):
        voucher = create_voucher(
            self.company, self.fy, Voucher.JOURNAL, date(2027, 1, 1),
            entries=[
                {"ledger_account": self.ledger("1001"), "debit": "100"},
                {"ledger_account": self.ledger("4003"), "credit": "100"},
            ],
        )
        with self.assertRaises(ValueError):
            post_voucher(voucher)


class BusinessDocumentIntegrationTests(AccountingBase):
    def test_mandatory_accounting_scenario(self):
        """The spec's acceptance scenario, end to end."""
        from accounting.integration import (
            post_purchase_voucher,
            post_receipt_voucher,
            post_sale_voucher,
        )
        from customers.models import CustomerPayment

        # --- Opening capital: 500,000 (DR Cash, CR Capital) ---
        post_voucher(self.create_opening_voucher(), created_by=self.user)
        self.assertEqual(self.balance("1001"), Decimal("500000"))
        self.assertEqual(self.balance("3001"), Decimal("-500000"))

        # --- Purchase: 100,000 + 13,000 VAT on credit ---
        purchase = self.create_purchase()
        post_purchase_voucher(purchase, created_by=self.user)
        self.assertEqual(self.balance("1004"), Decimal("100000"))  # Inventory
        self.assertEqual(self.balance("1005"), Decimal("13000"))  # VAT Input
        supplier_net = get_ledger_balance(get_supplier_ledger(self.supplier))["net"]
        self.assertEqual(supplier_net, Decimal("-113000"))  # we owe the supplier (credit)

        # --- Sale: 150,000 + 19,500 VAT, COGS 100,000 ---
        sale = self.create_sale()
        post_sale_voucher(sale, created_by=self.user)
        customer_net = get_ledger_balance(get_customer_ledger(self.customer))["net"]
        self.assertEqual(customer_net, Decimal("169500"))  # receivable
        self.assertEqual(self.balance("4001"), Decimal("-150000"))  # Sales (credit)
        self.assertEqual(self.balance("2002"), Decimal("-19500"))  # VAT Output (credit)
        self.assertEqual(self.balance("5001"), Decimal("100000"))  # COGS
        self.assertEqual(self.balance("1004"), Decimal("0"))  # Inventory back to 0

        # --- Customer pays in full ---
        payment = CustomerPayment.objects.create(
            customer=self.customer, amount=Decimal("169500"), payment_date=date(2025, 10, 1), payment_method="CASH"
        )
        post_receipt_voucher(payment, created_by=self.user)
        self.assertEqual(get_ledger_balance(get_customer_ledger(self.customer))["net"], Decimal("0"))
        self.assertEqual(self.balance("1001"), Decimal("669500"))  # 500,000 opening + 169,500 receipt

        # --- Trial balance balances ---
        rows, debit_total, credit_total = get_trial_balance(self.company, self.fy)
        self.assertEqual(debit_total, credit_total)
        self.assertGreater(debit_total, Decimal("0"))

        # --- VAT payable = output - input = 19,500 - 13,000 = 6,500 ---
        vat_payable = abs(self.balance("2002")) - abs(self.balance("1005"))
        self.assertEqual(vat_payable, Decimal("6500"))

        # --- Balance sheet: Assets = Liabilities + Equity (gross VAT) ---
        assets = sum(r["debit"] for r in rows if r["ledger"].group.group_type == AccountGroup.ASSET)
        liabilities = sum(r["credit"] for r in rows if r["ledger"].group.group_type == AccountGroup.LIABILITY)
        equity = sum(r["credit"] for r in rows if r["ledger"].group.group_type == AccountGroup.EQUITY)
        income = sum(r["credit"] for r in rows if r["ledger"].group.group_type == AccountGroup.INCOME)
        expense = sum(r["debit"] for r in rows if r["ledger"].group.group_type == AccountGroup.EXPENSE)
        pnl = income - expense
        self.assertEqual(assets, liabilities + equity + pnl)

        # Gross profit 150,000 - 100,000 = 50,000
        self.assertEqual(pnl, Decimal("50000"))

    def test_sale_return_voucher_reverses_receivable(self):
        from accounting.integration import post_sale_return_voucher, post_sale_voucher
        from sales.models import SaleReturn, SaleReturnItem

        sale = self.create_sale(taxable="150000", vat="19500", cogs="100000")
        post_sale_voucher(sale, created_by=self.user)
        item = sale.items.first()
        ret = SaleReturn.objects.create(
            company=self.company, return_number="RTN-0001", sale=sale, customer=self.customer,
            subtotal=Decimal("150000"), taxable_amount=Decimal("150000"),
            vat_amount=Decimal("19500"), grand_total=Decimal("169500"), reason="defective",
            created_by=self.user,
        )
        SaleReturn.objects.filter(pk=ret.pk).update(return_date=date(2025, 9, 15))
        ret.refresh_from_db()
        SaleReturnItem.objects.create(
            sale_return=ret, sale_item=item, product=item.product, quantity=1,
            unit_price=Decimal("150000"), vat_rate=Decimal("13"), vat_amount=Decimal("19500"),
            line_total=Decimal("169500"),
        )
        post_sale_return_voucher(ret, created_by=self.user)
        self.assertEqual(get_ledger_balance(get_customer_ledger(self.customer))["net"], Decimal("0"))
        self.assertEqual(self.balance("4002"), Decimal("150000"))  # Sales Return (debit)
        self.assertEqual(self.balance("2002"), Decimal("0"))  # VAT Output cancelled

    def test_purchase_return_voucher_reduces_payable(self):
        from accounting.integration import post_purchase_return_voucher, post_purchase_voucher
        from purchases.models import PurchaseReturn

        purchase = self.create_purchase()
        post_purchase_voucher(purchase, created_by=self.user)
        ret = PurchaseReturn.objects.create(
            purchase=purchase, product=purchase.items.first().product,
            quantity=1, amount=Decimal("113000"), reason="damaged",
        )
        PurchaseReturn.objects.filter(pk=ret.pk).update(return_date=date(2025, 8, 10))
        ret.refresh_from_db()
        post_purchase_return_voucher(ret, created_by=self.user)
        self.assertEqual(get_ledger_balance(get_supplier_ledger(self.supplier))["net"], Decimal("0"))
        self.assertEqual(self.balance("1004"), Decimal("0"))
        self.assertEqual(self.balance("1005"), Decimal("0"))

    def test_voucher_number_sequence_is_unique(self):
        from accounting.services import next_voucher_number

        numbers = {next_voucher_number(self.company, self.fy, Voucher.JOURNAL) for _ in range(10)}
        self.assertEqual(len(numbers), 10)
        self.assertIn("JRN-0001", numbers)


class DocumentSequenceTests(TestCase):
    def setUp(self):
        from accounting.services import ensure_chart_of_accounts

        self.company = Company.objects.create(name="Seq Co", is_active=True)
        ensure_chart_of_accounts(self.company)

    def test_invoice_sequences_seed_from_existing_data(self):
        from billing.models import DocumentSequence
        from billing.services import next_document_number

        Customer.objects.create(company=self.company, name="Old", phone="9800000000", customer_code="CUS-0007")
        number = next_document_number(
            self.company, DocumentSequence.CUSTOMER, prefix="CUS-", seed_model=Customer, seed_field="customer_code"
        )
        self.assertEqual(number, "CUS-0008")
        self.assertTrue(DocumentSequence.objects.filter(company=self.company, document_type=DocumentSequence.CUSTOMER).exists())

    def test_invoice_sequences_run_simultaneously_are_unique(self):
        from billing.models import DocumentSequence
        from billing.services import next_document_number

        numbers = {
            next_document_number(self.company, DocumentSequence.CUSTOMER, prefix="CUS-", seed_model=Customer, seed_field="customer_code")
            for _ in range(10)
        }
        self.assertEqual(len(numbers), 10)