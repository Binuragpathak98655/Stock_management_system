"""Verify document numbering: no duplicate invoice/return/customer/supplier numbers."""
from django.core.management.base import BaseCommand

from customers.models import Customer
from purchases.models import Purchase, PurchaseReturn
from sales.models import Sale, SaleReturn
from suppliers.models import Supplier


class Command(BaseCommand):
    help = "Verify document numbering is unique per company across invoices, returns and party codes."

    def handle(self, *args, **options):
        problems = []

        def check(qs, field, label):
            seen = {}
            for obj in qs:
                value = getattr(obj, field)
                company_id = getattr(obj, "company_id", None)
                if value:
                    key = (company_id, value)
                    if key in seen:
                        problems.append(f"Duplicate {label}: {value} (ids {seen[key]} and {obj.pk})")
                    seen[key] = obj.pk

        check(Sale.objects.all(), "invoice_no", "sale invoice")
        check(Purchase.objects.all(), "invoice_no", "purchase invoice")
        check(SaleReturn.objects.all(), "return_number", "sale return")
        check(Customer.objects.all(), "customer_code", "customer code")
        check(Supplier.objects.all(), "supplier_code", "supplier code")

        if problems:
            for p in problems:
                self.stderr.write(f"PROBLEM: {p}")
            self.stderr.write(self.style.ERROR(f"Document verification FAILED: {len(problems)} problem(s)."))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("Documents verified: all numbers unique."))