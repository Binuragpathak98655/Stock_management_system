from django.contrib import admin

from .models import Sale, SaleItem, SaleReturn, SaleReturnItem


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = ("line_total", "discount_amount", "taxable_amount", "vat_amount")
    can_delete = False


class SaleReturnItemInline(admin.TabularInline):
    model = SaleReturnItem
    extra = 0
    readonly_fields = ("line_total", "vat_amount")
    can_delete = False


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("invoice_no", "customer", "sale_date", "status", "sale_type", "grand_total", "paid_amount", "payment_status")
    list_filter = ("status", "sale_type", "payment_status", "sale_date")
    search_fields = ("invoice_no", "customer__name", "customer__customer_code")
    readonly_fields = ("invoice_no", "created_at", "updated_at")
    inlines = [SaleItemInline]

    def has_delete_permission(self, request, obj=None):
        return obj is None or obj.status == Sale.Status.DRAFT


@admin.register(SaleReturn)
class SaleReturnAdmin(admin.ModelAdmin):
    list_display = ("return_number", "sale", "customer", "return_date", "grand_total", "reason")
    list_filter = ("status", "return_date")
    search_fields = ("return_number", "sale__invoice_no", "customer__name")
    readonly_fields = ("return_number", "subtotal", "discount", "taxable_amount", "vat_amount", "grand_total")
    inlines = [SaleReturnItemInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False