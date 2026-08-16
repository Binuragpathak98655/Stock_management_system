from django.contrib import admin

from .models import Supplier, SupplierPayment


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("supplier_code", "name", "company", "contact_person", "phone", "email", "pan_vat_number", "outstanding_balance", "is_active")
    list_filter = ("is_active",)
    search_fields = ("supplier_code", "name", "company", "phone", "email", "pan_vat_number")


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):
    list_display = ("supplier", "amount", "payment_date", "payment_method", "created_by")
    list_filter = ("payment_method", "payment_date")