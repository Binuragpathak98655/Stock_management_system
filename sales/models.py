from decimal import Decimal

from django.db import models

from accounts.models import User
from company.services import get_default_company_id
from customers.models import Customer
from products.models import Product


class Sale(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        POSTED = "POSTED", "Posted"
        CANCELLED = "CANCELLED", "Cancelled"
        RETURNED = "RETURNED", "Returned"

    class SaleType(models.TextChoices):
        CASH = "CASH", "Cash"
        CREDIT = "CREDIT", "Credit"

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
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="sales")
    sale_date = models.DateField()
    company = models.ForeignKey(
        "company.Company",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales",
        default=get_default_company_id,
    )
    financial_year = models.ForeignKey(
        "company.FinancialYear", on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )
    invoice_date_bs = models.CharField("Miti date", max_length=10, blank=True, help_text="Auto-filled BS date (2083/03/21)")
    invoice_time = models.CharField(max_length=10, blank=True, help_text="e.g. 06:39 PM")
    party_pan = models.CharField("Customer PAN", max_length=50, blank=True)
    reference_number = models.CharField("Party reference", max_length=50, blank=True, help_text="Customer purchase order / reference number")
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_MODES, blank=True, default="CASH")
    amount_in_words = models.TextField(blank=True, editable=False)
    terms = models.TextField(blank=True, help_text="Invoice-level terms (defaults to company terms)")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    sale_type = models.CharField(max_length=20, choices=SaleType.choices, default=SaleType.CREDIT)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name="Tax / VAT (%)")
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-sale_date", "-id"]
        indexes = [
            models.Index(fields=["customer", "sale_date"]),
            models.Index(fields=["status", "sale_date"]),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(paid_amount__gte=0), name="sale_paid_amount_gte_0"),
            models.CheckConstraint(condition=models.Q(discount__gte=0), name="sale_discount_gte_0"),
            models.CheckConstraint(condition=models.Q(tax_rate__gte=0), name="sale_tax_rate_gte_0"),
            models.UniqueConstraint(
                fields=["company", "financial_year", "invoice_no"], name="sale_invoice_unique_per_company_year"
            ),
        ]

    def __str__(self):
        return self.invoice_no

    @property
    def due_amount(self):
        return self.grand_total - self.paid_amount

    @property
    def is_draft(self):
        return self.status == self.Status.DRAFT

    @property
    def is_posted(self):
        return self.status in (self.Status.POSTED, self.Status.RETURNED)

    @property
    def gross_profit(self):
        return sum((i.profit for i in self.items.all()), Decimal("0"))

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

    @property
    def cogs(self):
        return sum((i.quantity * i.unit_cost for i in self.items.all()), Decimal("0"))

    def refresh_payment_status(self):
        if self.grand_total <= 0:
            return
        if self.paid_amount >= self.grand_total:
            self.payment_status = self.PaymentStatus.PAID
        elif self.paid_amount > 0:
            self.payment_status = self.PaymentStatus.PARTIAL
        else:
            self.payment_status = self.PaymentStatus.UNPAID
        self.save(update_fields=["payment_status"])


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_items")
    hs_code = models.CharField(max_length=50, blank=True, verbose_name="HS Code")
    description = models.CharField(max_length=255, blank=True, help_text="Invoice description (snapshotted at entry time)")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=30, blank=True, help_text="e.g. Bottle / Case (snapshotted)")
    package_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    package_unit = models.CharField(max_length=30, blank=True, help_text="e.g. Case")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="sale_item_quantity_gt_0"),
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="sale_item_unit_price_gte_0"),
            models.CheckConstraint(condition=models.Q(unit_cost__gte=0), name="sale_item_unit_cost_gte_0"),
            models.CheckConstraint(condition=models.Q(discount_percent__gte=0, discount_percent__lte=100), name="sale_item_discount_percent_range"),
            models.CheckConstraint(condition=models.Q(vat_rate__gte=0), name="sale_item_vat_rate_gte_0"),
        ]

    def __str__(self):
        return f"{self.sale.invoice_no}: {self.product.name}"

    @property
    def cost_price(self):
        return self.unit_cost

    @property
    def profit(self):
        """Gross profit excludes VAT: (taxable revenue) - (quantity x unit cost)."""
        return self.taxable_amount - (self.quantity * self.unit_cost)


class SaleReturn(models.Model):
    class Status(models.TextChoices):
        POSTED = "POSTED", "Posted"
        CANCELLED = "CANCELLED", "Cancelled"

    company = models.ForeignKey(
        "company.Company", on_delete=models.PROTECT, related_name="sale_returns", null=True, blank=True
    )
    return_number = models.CharField(max_length=50, unique=True)
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="returns")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="sale_returns")
    return_date = models.DateField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.POSTED)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reason = models.CharField(max_length=255)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.return_number}: {self.sale.invoice_no}"


class SaleReturnItem(models.Model):
    sale_return = models.ForeignKey(SaleReturn, on_delete=models.CASCADE, related_name="items")
    sale_item = models.ForeignKey(SaleItem, on_delete=models.PROTECT, related_name="return_items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_return_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="sale_return_item_quantity_gt_0"),
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="sale_return_item_unit_price_gte_0"),
        ]

    def __str__(self):
        return f"{self.sale_return.return_number}: {self.product.name}"