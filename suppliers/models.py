from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

from accounts.models import User
from company.services import get_default_company_id


class Supplier(models.Model):
    company = models.ForeignKey(
        "company.Company", on_delete=models.PROTECT, related_name="suppliers", default=get_default_company_id
    )
    name = models.CharField(max_length=200)
    supplier_code = models.CharField(max_length=20, blank=True, verbose_name="Supplier code")
    business_name = models.CharField(max_length=200, blank=True, verbose_name="Supplier company name")
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    mobile = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    pan_vat_number = models.CharField(max_length=50, blank=True, verbose_name="PAN / VAT number")
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    credit_limit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    accounting_ledger = models.OneToOneField(
        "accounting.LedgerAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supplier",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "supplier_code"], name="unique_supplier_code_per_company"),
            models.CheckConstraint(
                condition=Q(opening_balance__gte=0), name="supplier_opening_balance_non_negative"
            ),
            models.CheckConstraint(condition=Q(credit_limit__gte=0), name="supplier_credit_limit_non_negative"),
        ]

    def __str__(self):
        return f"{self.supplier_code} {self.name}".strip()

    def save(self, *args, **kwargs):
        if not self.supplier_code:
            self.supplier_code = self._next_code(self.company_id)
        super().save(*args, **kwargs)

    @classmethod
    def _next_code(cls, company_id=None):
        from billing.models import DocumentSequence
        from billing.services import next_document_number

        company = None
        if company_id:
            from company.models import Company

            company = Company.objects.filter(pk=company_id).first()
        return next_document_number(
            company,
            DocumentSequence.SUPPLIER,
            prefix="SUP-",
            seed_model=Supplier,
            seed_field="supplier_code",
        )

    @property
    def total_purchases(self):
        from purchases.models import Purchase

        qs = self.purchases.exclude(status=Purchase.Status.CANCELLED)
        return qs.aggregate(t=Sum("grand_total"))["t"] or 0

    @property
    def total_paid(self):
        return self.payments.aggregate(t=Sum("amount"))["t"] or 0

    @property
    def total_returns(self):
        from purchases.models import PurchaseReturn

        return PurchaseReturn.objects.filter(purchase__supplier=self).aggregate(t=Sum("amount"))["t"] or 0

    @property
    def outstanding_balance(self):
        return self.opening_balance + self.total_purchases - self.total_paid - self.total_returns


class SupplierPayment(models.Model):
    PAYMENT_METHODS = [
        ("CASH", "Cash"),
        ("BANK", "Bank Transfer"),
        ("CHEQUE", "Cheque"),
        ("MOBILE", "Mobile Banking"),
        ("CARD", "Card"),
    ]
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="payments")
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
        return f"{self.supplier.name}: {self.amount}"