from django.contrib import admin

from .models import Customer, CustomerPayment


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "contact_person", "phone", "email", "receivables", "is_active")
    search_fields = ("name", "company", "phone", "email")


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(admin.ModelAdmin):
    list_display = ("customer", "amount", "payment_date", "payment_method", "created_by")
    list_filter = ("payment_method", "payment_date")