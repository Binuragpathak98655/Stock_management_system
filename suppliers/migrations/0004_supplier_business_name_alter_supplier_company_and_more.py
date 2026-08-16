# Rewritten by hand: the old CharField `company` (supplier's business name)
# must be preserved into `business_name` BEFORE the new company FK lands.

import company.services
import django.db.models.deletion
from django.db import migrations, models


def copy_company_text(apps, schema_editor):
    Supplier = apps.get_model("suppliers", "Supplier")
    for supplier in Supplier.objects.exclude(company="").iterator():
        supplier.business_name = supplier.company
        supplier.save(update_fields=["business_name"])


class Migration(migrations.Migration):

    dependencies = [
        ("company", "0004_tally_company_architecture"),
        ("suppliers", "0003_backfill_supplier_codes"),
    ]

    operations = [
        migrations.AddField(
            model_name="supplier",
            name="business_name",
            field=models.CharField(
                blank=True, max_length=200, verbose_name="Supplier company name"
            ),
        ),
        migrations.RunPython(copy_company_text, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="supplier",
            name="company",
        ),
        migrations.AddField(
            model_name="supplier",
            name="company",
            field=models.ForeignKey(
                default=company.services.get_default_company_id,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="suppliers",
                to="company.company",
            ),
        ),
        migrations.AlterField(
            model_name="supplier",
            name="supplier_code",
            field=models.CharField(
                blank=True, max_length=20, verbose_name="Supplier code"
            ),
        ),
        migrations.AddConstraint(
            model_name="supplier",
            constraint=models.UniqueConstraint(
                fields=("company", "supplier_code"),
                name="unique_supplier_code_per_company",
            ),
        ),
    ]