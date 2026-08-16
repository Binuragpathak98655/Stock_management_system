from django.core.management.base import BaseCommand

from inventory.models import StockTransaction
from products.models import Product


class Command(BaseCommand):
    help = (
        "Create OPENING StockTransactions from Product.opening_stock. Idempotent: "
        "products that already have an OPENING transaction are skipped."
    )

    def handle(self, *args, **options):
        created = 0
        skipped = 0
        for product in Product.objects.all().order_by("id"):
            if StockTransaction.objects.filter(
                product=product, transaction_type=StockTransaction.OPENING
            ).exists():
                skipped += 1
                continue
            if product.opening_stock > 0:
                StockTransaction.objects.create(
                    product=product,
                    transaction_type=StockTransaction.OPENING,
                    quantity=product.opening_stock,
                    unit_cost=product.purchase_price,
                    note="Opening stock",
                )
                created += 1
                self.stdout.write(f"-> OPENING +{product.opening_stock} for {product.sku} ({product.name})")
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"Done: {created} opening transactions created, {skipped} skipped."))