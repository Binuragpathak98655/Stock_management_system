# Rewritten by hand: the old CharField `company` (customer's business name)
# must be preserved into `business_name` BEFORE the new company FK lands.

import company.services
import django.db.models.deletion
from django.db import migrations, models


def copy_company_text(apps, schema_editor):
    Customer = apps.get_model("customers", "Customer")
    for customer in Customer.objects.exclude(company="").iterator():
        customer.business_name = customer.company
        customer.save(update_fields=["business_name"])


class Migration(migrations.Migration):

    dependencies = [
        ("company", "0004_tally_company_architecture"),
        ("customers", "0002_customer_phase3"),
    ]

    operations = [
        migrations.AddField(
            model_name="customer",
            name="business_name",
            field=models.CharField(
                blank=True, max_length=200, verbose_name="Customer company name"
            ),
        ),
        migrations.RunPython(copy_company_text, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="customer",
            name="company",
        ),
        migrations.AddField(
            model_name="customer",
            name="company",
            field=models.ForeignKey(
                default=company.services.get_default_company_id,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="customers",
                to="company.company",
            ),
        ),
        migrations.AlterField(
            model_name="customer",
            name="customer_code",
            field=models.CharField(
                blank=True, default="", max_length=50, verbose_name="Customer Code"
            ),
        ),
        migrations.AddConstraint(
            model_name="customer",
            constraint=models.UniqueConstraint(
                fields=("company", "customer_code"),
                name="unique_customer_code_per_company",
            ),
        ),
    ]