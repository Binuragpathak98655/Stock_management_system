from django.contrib import admin

from .models import Purchase, PurchaseItem, PurchaseReturn


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 0
    readonly_fields = ("line_total",)


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ("invoice_no", "supplier", "purchase_date", "grand_total", "paid_amount", "payment_status")
    list_filter = ("payment_status", "purchase_date")
    search_fields = ("invoice_no", "supplier__name")
    inlines = [PurchaseItemInline]


@admin.register(PurchaseReturn)
class PurchaseReturnAdmin(admin.ModelAdmin):
    list_display = ("purchase", "product", "quantity", "amount", "reason", "return_date")