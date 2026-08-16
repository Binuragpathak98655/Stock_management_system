from django.db import migrations, models


def backfill_customer_codes(apps, schema_editor):
    Customer = apps.get_model("customers", "Customer")
    counter = 0
    for customer in Customer.objects.order_by("id"):
        if customer.customer_code:
            continue
        counter += 1
        customer.customer_code = f"CUS-{counter:04d}"
        customer.save(update_fields=["customer_code"])


class Migration(migrations.Migration):

    dependencies = [
        ("customers", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="customer",
            name="customer_code",
            field=models.CharField(blank=True, default="", max_length=50, verbose_name="Customer Code"),
        ),
        migrations.AddField(
            model_name="customer",
            name="customer_type",
            field=models.CharField(
                choices=[("INDIVIDUAL", "Individual"), ("BUSINESS", "Business")],
                default="BUSINESS",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="mobile",
            field=models.CharField(blank=True, help_text="Mobile number for SMS / contact", max_length=20),
        ),
        migrations.AddField(
            model_name="customer",
            name="pan_vat_number",
            field=models.CharField(blank=True, max_length=50, verbose_name="PAN / VAT Number"),
        ),
        migrations.AddField(
            model_name="customer",
            name="credit_limit",
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                help_text="0 = no credit allowed. Credit sales that exceed this limit are rejected.",
                max_digits=12,
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="notes",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="customer",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddConstraint(
            model_name="customer",
            constraint=models.CheckConstraint(condition=models.Q(("opening_balance__gte", 0)), name="customer_opening_balance_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="customer",
            constraint=models.CheckConstraint(condition=models.Q(("credit_limit__gte", 0)), name="customer_credit_limit_gte_0"),
        ),
        migrations.RunPython(backfill_customer_codes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="customer",
            name="customer_code",
            field=models.CharField(blank=True, default="", max_length=50, unique=True, verbose_name="Customer Code"),
        ),
    ]