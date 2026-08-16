from django.contrib import admin

from .models import Customer, CustomerPayment


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("customer_code", "name", "customer_type", "phone", "mobile", "receivables", "credit_limit", "is_active")
    list_filter = ("customer_type", "is_active")
    search_fields = ("customer_code", "name", "company", "phone", "mobile", "email", "pan_vat_number")
    readonly_fields = ("customer_code", "created_at", "updated_at")


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(admin.ModelAdmin):
    list_display = ("customer", "amount", "payment_date", "payment_method", "created_by")
    list_filter = ("payment_method", "payment_date")
    readonly_fields = ("customer", "amount", "payment_date", "payment_method", "reference", "note", "created_by", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False