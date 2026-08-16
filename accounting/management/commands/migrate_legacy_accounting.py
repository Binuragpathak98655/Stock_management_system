"""Migrate pre-accounting business documents into the double-entry ledger.

Idempotent: every bridge function skips vouchers that already exist, so this
command can be run repeatedly and is safe to run against production data.

Company resolution for legacy rows (company=None) falls back to the related
party's company so old purchases/sales still reach the ledger.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from accounting.integration import (
    post_expense_voucher,
    post_payment_voucher,
    post_purchase_return_voucher,
    post_purchase_voucher,
    post_receipt_voucher,
    post_sale_return_voucher,
    post_sale_voucher,
)
from accounting.services import ensure_chart_of_accounts
from company.models import Company


class Command(BaseCommand):
    help = "Create accounting vouchers for all existing posted business documents (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--company", type=int, default=None, help="Migrate only this company id.")
        parser.add_argument("--verbose", action="store_true", help="Log every row.")

    def handle(self, *args, **options):
        company_id = options["company"]
        companies = Company.objects.filter(id=company_id) if company_id else Company.objects.all()

        for company in companies:
            self.stdout.write(f"Company {company.id} {company.name}: ensuring chart of accounts")
            ensure_chart_of_accounts(company)

        counters = {
            "sales": 0, "sale_returns": 0, "purchases": 0, "purchase_returns": 0,
            "receipts": 0, "payments": 0, "expenses": 0, "errors": [],
        }

        def company_of(obj, party_attr):
            c = getattr(obj, "company", None)
            if c is not None:
                return c
            party = getattr(obj, party_attr, None)
            return getattr(party, "company", None)

        def run(fn, obj, key, party_attr):
            if company_id and company_of(obj, party_attr) and company_of(obj, party_attr).id != company_id:
                return False
            try:
                with transaction.atomic():
                    result = fn(obj)
                if result is not None:
                    counters[key] += 1
                    if options["verbose"]:
                        self.stdout.write(f"  posted {key}: {obj}")
            except Exception as exc:  # noqa: BLE001 - keep migrating the rest
                counters["errors"].append(f"{key} {obj}: {exc}")
                self.stderr.write(f"  ERROR {key} {obj}: {exc}")
            return True

        # ---- Sales ----
        from sales.models import Sale, SaleReturn

        for sale in Sale.objects.filter(status__in=[Sale.Status.POSTED, Sale.Status.RETURNED]):
            run(post_sale_voucher, sale, "sales", "customer")
        for ret in SaleReturn.objects.filter(status=SaleReturn.Status.POSTED):
            run(post_sale_return_voucher, ret, "sale_returns", "customer")

        # ---- Purchases ----
        from purchases.models import Purchase, PurchaseReturn

        for purchase in Purchase.objects.filter(status=Purchase.Status.POSTED):
            run(post_purchase_voucher, purchase, "purchases", "supplier")
        for ret in PurchaseReturn.objects.all():
            run(post_purchase_return_voucher, ret, "purchase_returns", None)

        # ---- Receipts / payments / expenses ----
        from customers.models import CustomerPayment
        from payments.models import Expense
        from suppliers.models import SupplierPayment

        for payment in CustomerPayment.objects.all():
            run(post_receipt_voucher, payment, "receipts", "customer")
        for payment in SupplierPayment.objects.all():
            run(post_payment_voucher, payment, "payments", "supplier")
        for expense in Expense.objects.all():
            run(post_expense_voucher, expense, "expenses", None)

        self.stdout.write(self.style.SUCCESS(
            "Done. Posted: "
            f"{counters['sales']} sales, {counters['sale_returns']} sale returns, "
            f"{counters['purchases']} purchases, {counters['purchase_returns']} purchase returns, "
            f"{counters['receipts']} receipts, {counters['payments']} payments, {counters['expenses']} expenses."
        ))
        if counters["errors"]:
            self.stderr.write(self.style.ERROR(f"{len(counters['errors'])} errors logged above."))