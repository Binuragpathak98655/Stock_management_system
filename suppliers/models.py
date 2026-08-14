from django.db import models
from django.db.models import Sum
from django.utils import timezone

from accounts.models import User


class Supplier(models.Model):
    name = models.CharField(max_length=200)
    company = models.CharField(max_length=200, blank=True)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def total_purchases(self):
        return self.purchases.aggregate(t=Sum("grand_total"))["t"] or 0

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