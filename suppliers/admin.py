from django.contrib import admin

from .models import Supplier, SupplierPayment


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "contact_person", "phone", "email", "outstanding_balance", "is_active")
    search_fields = ("name", "company", "phone", "email")


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):
    list_display = ("supplier", "amount", "payment_date", "payment_method", "created_by")
    list_filter = ("payment_method", "payment_date")