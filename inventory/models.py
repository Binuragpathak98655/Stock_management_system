from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models import Sum

from accounts.models import User


class StockTransaction(models.Model):
    OPENING = "OPENING"
    PURCHASE = "PURCHASE"
    SALE = "SALE"
    PURCHASE_RETURN = "PURCHASE_RETURN"
    SALE_RETURN = "SALE_RETURN"
    ADJUSTMENT_IN = "ADJUSTMENT_IN"
    ADJUSTMENT_OUT = "ADJUSTMENT_OUT"
    DAMAGE = "DAMAGE"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"

    TYPE_CHOICES = [
        (OPENING, "Opening Stock"),
        (PURCHASE, "Purchase"),
        (SALE, "Sale"),
        (PURCHASE_RETURN, "Purchase Return"),
        (SALE_RETURN, "Sale Return"),
        (ADJUSTMENT_IN, "Adjustment In"),
        (ADJUSTMENT_OUT, "Adjustment Out"),
        (DAMAGE, "Damaged"),
        (TRANSFER_IN, "Transfer In"),
        (TRANSFER_OUT, "Transfer Out"),
    ]

    # Types that INCREASE stock
    POSITIVE_TYPES = (OPENING, PURCHASE, SALE_RETURN, ADJUSTMENT_IN)
    # Types that DECREASE stock
    NEGATIVE_TYPES = (SALE, PURCHASE_RETURN, ADJUSTMENT_OUT, DAMAGE)

    product = models.ForeignKey("products.Product", on_delete=models.CASCADE, related_name="stock_transactions")
    transaction_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    reference_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    reference_id = models.PositiveBigIntegerField(null=True, blank=True)
    reference = GenericForeignKey("reference_type", "reference_id")
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["product", "created_at"])]

    def __str__(self):
        sign = "+" if self.transaction_type in self.POSITIVE_TYPES else "-"
        return f"{self.product.name} {sign}{self.quantity} ({self.get_transaction_type_display()})"

    @property
    def signed_quantity(self):
        return self.quantity if self.transaction_type in self.POSITIVE_TYPES else -self.quantity

    @classmethod
    def stock_for(cls, product):
        from django.db.models import Case, DecimalField, When

        return (
            cls.objects.filter(product=product)
            .aggregate(
                total=Sum(
                    Case(
                        When(transaction_type__in=cls.POSITIVE_TYPES, then="quantity"),
                        When(transaction_type__in=cls.NEGATIVE_TYPES, then=-models.F("quantity")),
                        default=0,
                        output_field=DecimalField(max_digits=14, decimal_places=3),
                    )
                )
            )["total"]
            or 0
        )

    @classmethod
    def reference_for(cls, obj):
        ct = ContentType.objects.get_for_model(obj)
        return ct, obj.pk


class StockAdjustment(models.Model):
    adjustment_no = models.CharField(max_length=20, unique=True)
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, related_name="adjustments")
    adjustment_type = models.CharField(
        max_length=20,
        choices=[
            (StockTransaction.ADJUSTMENT_IN, "Adjustment In"),
            (StockTransaction.ADJUSTMENT_OUT, "Adjustment Out"),
            (StockTransaction.DAMAGE, "Damaged"),
        ],
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    reason = models.CharField(max_length=255)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.adjustment_no

    @property
    def direction_label(self):
        return self.get_adjustment_type_display()


class Warehouse(models.Model):
    name = models.CharField(max_length=100, unique=True)
    address = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class StockTransfer(models.Model):
    transfer_no = models.CharField(max_length=20, unique=True)
    from_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="transfers_out")
    to_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="transfers_in")
    transfer_date = models.DateField(auto_now_add=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.transfer_no


class StockTransferItem(models.Model):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, related_name="transfer_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)

    def __str__(self):
        return f"{self.transfer.transfer_no}: {self.product.name} x {self.quantity}"