from django.core.management.base import BaseCommand, CommandError

from company.models import Company
from company.services import get_default_company


class Command(BaseCommand):
    help = (
        "Assign existing data (created before multi-company support) to a company. "
        "Idempotent: only rows whose company is the system-created 'Default Company' "
        "are moved, so it can be re-run safely."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--company-id",
            type=int,
            required=True,
            help="Primary key of the company that receives the existing data.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Report what would be moved without changing anything.")

    MODELS = [
        "products.Product",
        "products.Category",
        "products.Unit",
        "products.Brand",
        "suppliers.Supplier",
        "customers.Customer",
        "inventory.StockTransaction",
        "inventory.Warehouse",
        "inventory.StockAdjustment",
        "inventory.StockTransfer",
        "payments.Expense",
    ]

    def handle(self, *args, **options):
        target = Company.objects.filter(pk=options["company_id"]).first()
        if not target:
            raise CommandError(f"Company with id {options['company_id']} does not exist.")
        default_company = get_default_company()
        if target.pk == default_company.pk:
            self.stdout.write("Target company IS the default company; nothing to move.")
            return

        from django.apps import apps

        total = 0
        for label in self.MODELS:
            model = apps.get_model(label)
            source_qs = model.objects.filter(company=default_company)
            count = source_qs.count()
            if count == 0:
                continue
            if options["dry_run"]:
                self.stdout.write(f"  {label}: {count} row(s) would move to '{target.name}'")
            else:
                source_qs.update(company=target)
                self.stdout.write(f"  {label}: moved {count} row(s) to '{target.name}'")
            total += count
        self.stdout.write(self.style.SUCCESS(f"Done. {total} row(s) {'would be' if options['dry_run'] else ''} assigned."))