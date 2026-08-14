from django.contrib import admin

from .models import Sale, SaleItem, SaleReturn


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = ("line_total",)


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("invoice_no", "customer", "sale_date", "grand_total", "paid_amount", "payment_status")
    list_filter = ("payment_status", "sale_date")
    search_fields = ("invoice_no", "customer__name")
    inlines = [SaleItemInline]


@admin.register(SaleReturn)
class SaleReturnAdmin(admin.ModelAdmin):
    list_display = ("sale", "product", "quantity", "amount", "reason", "return_date")