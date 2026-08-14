from django.db import models
from django.db.models import Sum
from django.utils import timezone

from accounts.models import User


class Customer(models.Model):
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
    def total_sales(self):
        return self.sales.aggregate(t=Sum("grand_total"))["t"] or 0

    @property
    def total_received(self):
        return self.payments.aggregate(t=Sum("amount"))["t"] or 0

    @property
    def total_returns(self):
        from sales.models import SaleReturn

        return SaleReturn.objects.filter(sale__customer=self).aggregate(t=Sum("amount"))["t"] or 0

    @property
    def receivables(self):
        return self.opening_balance + self.total_sales - self.total_received - self.total_returns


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