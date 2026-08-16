from django.db import migrations, models
import django.db.models.deletion


def backfill_sales(apps, schema_editor):
    Sale = apps.get_model("sales", "Sale")
    for sale in Sale.objects.all():
        sale.status = "POSTED"
        sale.sale_type = "CASH" if sale.paid_amount >= sale.grand_total else "CREDIT"
        sale.taxable_amount = sale.subtotal - sale.discount
        sale.save(update_fields=["status", "sale_type", "taxable_amount"])


def backfill_returns(apps, schema_editor):
    SaleReturn = apps.get_model("sales", "SaleReturn")
    SaleReturnItem = apps.get_model("sales", "SaleReturnItem")
    counter = 0
    for ret in SaleReturn.objects.select_related("sale").order_by("id"):
        counter += 1
        ret.customer_id = ret.sale.customer_id
        ret.return_number = f"RTN-{counter:04d}"
        ret.status = "POSTED"
        ret.subtotal = ret.amount
        ret.taxable_amount = ret.amount
        ret.grand_total = ret.amount
        ret.save()
        item = ret.sale.items.filter(product_id=ret.product_id).first()
        unit_price = item.unit_price if item else ret.amount / ret.quantity
        SaleReturnItem.objects.create(
            sale_return=ret,
            sale_item=item,
            product_id=ret.product_id,
            quantity=ret.quantity,
            unit_price=unit_price,
            vat_rate=ret.sale.tax_rate,
            vat_amount=0,
            line_total=ret.amount,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0001_initial"),
        ("customers", "0002_customer_phase3"),
    ]

    operations = [
        migrations.AddField(
            model_name="sale",
            name="status",
            field=models.CharField(
                choices=[("DRAFT", "Draft"), ("POSTED", "Posted"), ("CANCELLED", "Cancelled"), ("RETURNED", "Returned")],
                default="DRAFT",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="sale",
            name="sale_type",
            field=models.CharField(choices=[("CASH", "Cash"), ("CREDIT", "Credit")], default="CREDIT", max_length=20),
        ),
        migrations.AddField(
            model_name="sale",
            name="taxable_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="sale",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name="saleitem",
            name="discount_percent",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=5),
        ),
        migrations.AddField(
            model_name="saleitem",
            name="discount_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12),
        ),
        migrations.AddField(
            model_name="saleitem",
            name="taxable_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="saleitem",
            name="vat_rate",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=5),
        ),
        migrations.AddField(
            model_name="saleitem",
            name="vat_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="customer",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="sale_returns",
                to="customers.customer",
            ),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="return_number",
            field=models.CharField(max_length=50, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="status",
            field=models.CharField(choices=[("POSTED", "Posted"), ("CANCELLED", "Cancelled")], default="POSTED", max_length=20),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="subtotal",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="discount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="taxable_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="vat_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12),
        ),
        migrations.AddField(
            model_name="salereturn",
            name="grand_total",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.CreateModel(
            name="SaleReturnItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=12)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=12)),
                ("vat_rate", models.DecimalField(decimal_places=2, default=0, max_digits=5)),
                ("vat_amount", models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ("line_total", models.DecimalField(decimal_places=2, max_digits=14)),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="sale_return_items",
                        to="products.product",
                    ),
                ),
                (
                    "sale_item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="return_items",
                        to="sales.saleitem",
                    ),
                ),
                (
                    "sale_return",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="items",
                        to="sales.salereturn",
                    ),
                ),
            ],
            options={
                "ordering": ["id"],
            },
        ),
        migrations.RunPython(backfill_sales, migrations.RunPython.noop),
        migrations.RunPython(backfill_returns, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="salereturn",
            name="product",
        ),
        migrations.RemoveField(
            model_name="salereturn",
            name="quantity",
        ),
        migrations.RemoveField(
            model_name="salereturn",
            name="amount",
        ),
        migrations.AlterField(
            model_name="salereturn",
            name="customer",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="sale_returns",
                to="customers.customer",
            ),
        ),
        migrations.AlterField(
            model_name="salereturn",
            name="return_number",
            field=models.CharField(max_length=50, unique=True),
        ),
        migrations.AddIndex(
            model_name="sale",
            index=models.Index(fields=["customer", "sale_date"], name="sales_sale_custome_e35bee_idx"),
        ),
        migrations.AddIndex(
            model_name="sale",
            index=models.Index(fields=["status", "sale_date"], name="sales_sale_status_7f16d7_idx"),
        ),
        migrations.AddConstraint(
            model_name="sale",
            constraint=models.CheckConstraint(condition=models.Q(("paid_amount__gte", 0)), name="sale_paid_amount_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="sale",
            constraint=models.CheckConstraint(condition=models.Q(("discount__gte", 0)), name="sale_discount_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="sale",
            constraint=models.CheckConstraint(condition=models.Q(("tax_rate__gte", 0)), name="sale_tax_rate_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="saleitem",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="sale_item_quantity_gt_0"),
        ),
        migrations.AddConstraint(
            model_name="saleitem",
            constraint=models.CheckConstraint(condition=models.Q(("unit_price__gte", 0)), name="sale_item_unit_price_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="saleitem",
            constraint=models.CheckConstraint(condition=models.Q(("unit_cost__gte", 0)), name="sale_item_unit_cost_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="saleitem",
            constraint=models.CheckConstraint(
                condition=models.Q(("discount_percent__gte", 0), ("discount_percent__lte", 100)),
                name="sale_item_discount_percent_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="saleitem",
            constraint=models.CheckConstraint(condition=models.Q(("vat_rate__gte", 0)), name="sale_item_vat_rate_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="salereturnitem",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="sale_return_item_quantity_gt_0"),
        ),
        migrations.AddConstraint(
            model_name="salereturnitem",
            constraint=models.CheckConstraint(condition=models.Q(("unit_price__gte", 0)), name="sale_return_item_unit_price_gte_0"),
        ),
    ]