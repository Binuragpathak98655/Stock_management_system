from decimal import Decimal

from django.db import models
from django.db.models import Sum
from django.utils import timezone

from accounts.models import User
from company.services import get_default_company_id


class Customer(models.Model):
    class CustomerType(models.TextChoices):
        INDIVIDUAL = "INDIVIDUAL", "Individual"
        BUSINESS = "BUSINESS", "Business"

    company = models.ForeignKey(
        "company.Company", on_delete=models.PROTECT, related_name="customers", default=get_default_company_id
    )
    name = models.CharField(max_length=200)
    customer_code = models.CharField(max_length=50, blank=True, default="", verbose_name="Customer Code")
    customer_type = models.CharField(max_length=20, choices=CustomerType.choices, default=CustomerType.BUSINESS)
    business_name = models.CharField(max_length=200, blank=True, verbose_name="Customer company name")
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20)
    mobile = models.CharField(max_length=20, blank=True, help_text="Mobile number for SMS / contact")
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    pan_vat_number = models.CharField(max_length=50, blank=True, verbose_name="PAN / VAT Number")
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    credit_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="0 = no credit allowed. Credit sales that exceed this limit are rejected.",
    )
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    accounting_ledger = models.OneToOneField(
        "accounting.LedgerAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "customer_code"], name="unique_customer_code_per_company"),
            models.CheckConstraint(condition=models.Q(opening_balance__gte=0), name="customer_opening_balance_gte_0"),
            models.CheckConstraint(condition=models.Q(credit_limit__gte=0), name="customer_credit_limit_gte_0"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.customer_code:
            self.customer_code = self._next_code()
        super().save(*args, **kwargs)

    def _next_code(self):
        from billing.models import DocumentSequence
        from billing.services import next_document_number

        return next_document_number(
            self.company,
            DocumentSequence.CUSTOMER,
            prefix="CUS-",
            seed_model=Customer,
            seed_field="customer_code",
        )

    @property
    def total_sales(self):
        from sales.models import Sale

        return (
            self.sales.filter(status__in=[Sale.Status.POSTED, Sale.Status.RETURNED]).aggregate(t=Sum("grand_total"))["t"] or 0
        )

    @property
    def total_received(self):
        return self.payments.aggregate(t=Sum("amount"))["t"] or 0

    @property
    def total_returns(self):
        from sales.models import SaleReturnItem

        return SaleReturnItem.objects.filter(sale_return__sale__customer=self).aggregate(t=Sum("line_total"))["t"] or 0

    @property
    def receivables(self):
        return self.opening_balance + self.total_sales - self.total_received - self.total_returns

    @property
    def credit_available(self):
        return self.credit_limit - max(self.receivables, Decimal("0"))

    @property
    def balance(self):
        return self.receivables


class CustomerPayment(models.Model):
    PAYMENT_METHODS = [
        ("CASH", "Cash"),
        ("BANK", "Bank Transfer"),
        ("CHEQUE", "Cheque"),
        ("MOBILE", "Mobile Banking"),
        ("CARD", "Card"),
    ]
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField(default=timezone.localdate)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default="CASH")
    reference = models.CharField(max_length=100, blank=True, help_text="Cheque no / transaction id / reference")
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.customer.name}: {self.amount}"