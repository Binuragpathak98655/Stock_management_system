"""Diagnostic stock reconciliation. Read-only: never modifies financial records."""
from django.core.management.base import BaseCommand
from django.db.models import Sum

from inventory.models import StockTransaction
from inventory.services import get_current_stock, get_stock_value
from products.models import Product


class Command(BaseCommand):
    help = "Diagnostic: report ledger-derived stock per product and flag discrepancies with the opening_stock field."

    def handle(self, *args, **options):
        problems = 0
        total_value = 0
        products = Product.objects.order_by("name")
        for product in products:
            stock = get_current_stock(product)
            opening_ledger = (
                StockTransaction.objects.filter(
                    product=product, transaction_type=StockTransaction.OPENING
                ).aggregate(total=Sum("quantity"))["total"]
                or 0
            )
            value = get_stock_value(product)
            total_value += value
            flag = ""
            if product.opening_stock != opening_ledger:
                flag = "  !! opening_stock field (%s) differs from OPENING ledger (%s)" % (
                    product.opening_stock,
                    opening_ledger,
                )
                problems += 1
            self.stdout.write(
                f"{product.sku:12} {product.name:30} stock={stock:10.3f}  value={value:12.2f}{flag}"
            )
        self.stdout.write(self.style.SUCCESS(f"\nTotal stock value (at cost): {total_value}"))
        if problems:
            self.stdout.write(self.style.WARNING(f"{problems} product(s) with opening discrepancies. Run `create_opening_stock_transactions` to fix."))
        else:
            self.stdout.write(self.style.SUCCESS("No discrepancies found."))