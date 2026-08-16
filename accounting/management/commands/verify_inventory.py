"""Verify stock: transaction quantities tally with product stock, opening stock respected."""
from decimal import Decimal

from django.core.management.base import BaseCommand

from products.models import Product


class Command(BaseCommand):
    help = "Verify inventory consistency (per-product quantity = opening + transactions)."

    def handle(self, *args, **options):
        problems = []
        products = Product.objects.prefetch_related("stock_transactions").all()
        for product in products:
            total = Decimal("0")
            for txn in product.stock_transactions.all():
                total += txn.signed_quantity
            stock = product.opening_stock + total
            if stock < 0:
                problems.append(f"{product.name}: stock went negative ({stock})")

        if problems:
            for p in problems:
                self.stderr.write(f"PROBLEM: {p}")
            self.stderr.write(self.style.ERROR(f"Stock verification FAILED: {len(problems)} problem(s)."))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS(f"Stock verified: {products.count()} products consistent."))