from django.db import models

from accounts.models import User
from company.services import get_default_company_id
from products.models import Product
from suppliers.models import Supplier


class Purchase(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        POSTED = "POSTED", "Posted"
        CANCELLED = "CANCELLED", "Cancelled"
        RETURNED = "RETURNED", "Returned"

    class PaymentStatus(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partially Paid"
        PAID = "PAID", "Paid"

    PAYMENT_MODES = [
        ("CASH", "Cash"),
        ("BANK", "Bank Transfer"),
        ("CREDIT", "Credit"),
    ]

    invoice_no = models.CharField(max_length=50)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchases")
    purchase_date = models.DateField()
    company = models.ForeignKey(
        "company.Company",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchases",
        default=get_default_company_id,
    )
    financial_year = models.ForeignKey(
        "company.FinancialYear", on_delete=models.PROTECT, null=True, blank=True, related_name="purchases"
    )
    invoice_date_bs = models.CharField("Miti date", max_length=10, blank=True, help_text="Auto-filled BS date (2083/03/21)")
    invoice_time = models.CharField(max_length=10, blank=True, help_text="e.g. 06:39 PM")
    party_pan = models.CharField("Supplier PAN", max_length=50, blank=True)
    reference_number = models.CharField("Supplier invoice no", max_length=50, blank=True, help_text="The supplier's own invoice number")
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_MODES, blank=True, default="CASH")
    amount_in_words = models.TextField(blank=True, editable=False)
    terms = models.TextField(blank=True, help_text="Invoice-level terms (defaults to company terms)")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name="Tax / VAT (%)")
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-purchase_date", "-id"]
        indexes = [models.Index(fields=["supplier", "purchase_date"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(discount__gte=0), name="purchase_discount_non_negative"),
            models.CheckConstraint(condition=models.Q(tax_rate__gte=0), name="purchase_tax_rate_non_negative"),
            models.CheckConstraint(condition=models.Q(paid_amount__gte=0), name="purchase_paid_amount_non_negative"),
            models.UniqueConstraint(
                fields=["company", "financial_year", "invoice_no"], name="purchase_invoice_unique_per_company_year"
            ),
        ]

    def __str__(self):
        return self.invoice_no

    @property
    def due_amount(self):
        return self.grand_total - self.paid_amount

    @property
    def stock_posted(self):
        return self.status != self.Status.DRAFT

    @property
    def unit_totals(self):
        """Unit-wise quantity totals: {"Bottle": 77, "Case": 20}.

        Different units are never added together blindly.
        """
        from collections import OrderedDict

        totals = OrderedDict()
        for item in self.items.all():
            unit = item.unit or (item.product.unit.short_name if item.product.unit_id else "")
            totals[unit] = totals.get(unit, 0) + item.quantity
        return totals

    def refresh_payment_status(self):
        if self.paid_amount >= self.grand_total and self.grand_total > 0:
            self.payment_status = self.PaymentStatus.PAID
        elif self.paid_amount > 0:
            self.payment_status = self.PaymentStatus.PARTIAL
        else:
            self.payment_status = self.PaymentStatus.UNPAID
        self.save(update_fields=["payment_status"])


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_items")
    hs_code = models.CharField(max_length=50, blank=True, verbose_name="HS Code")
    description = models.CharField(max_length=255, blank=True, help_text="Invoice description (snapshotted at entry time)")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=30, blank=True, help_text="e.g. Bottle / Case (snapshotted)")
    package_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    package_unit = models.CharField(max_length=30, blank=True, help_text="e.g. Case")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Unit cost")
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name="VAT (%)")
    vat_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="purchase_item_quantity_positive"),
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="purchase_item_unit_price_non_negative"),
            models.CheckConstraint(
                condition=models.Q(discount_percent__gte=0) & models.Q(discount_percent__lte=100),
                name="purchase_item_discount_percent_range",
            ),
            models.CheckConstraint(condition=models.Q(vat_rate__gte=0), name="purchase_item_vat_rate_non_negative"),
        ]

    def __str__(self):
        return f"{self.purchase.invoice_no}: {self.product.name}"

    @property
    def unit_cost(self):
        return self.unit_price

    @property
    def gross_amount(self):
        return self.quantity * self.unit_price


class PurchaseReturn(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="returns")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_returns")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    reason = models.CharField(max_length=255)
    return_date = models.DateField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="purchase_return_quantity_positive"),
        ]

    def __str__(self):
        return f"{self.purchase.invoice_no} return: {self.product.name}"