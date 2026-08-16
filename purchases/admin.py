from django.contrib import admin

from .models import Purchase, PurchaseItem, PurchaseReturn


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 0
    readonly_fields = ("discount_amount", "taxable_amount", "vat_amount", "line_total")
    can_delete = False


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ("invoice_no", "supplier", "purchase_date", "status", "grand_total", "paid_amount", "payment_status", "created_by", "created_at")
    list_filter = ("status", "payment_status", "purchase_date")
    search_fields = ("invoice_no", "supplier__name", "supplier__supplier_code")
    inlines = [PurchaseItemInline]
    readonly_fields = ("subtotal", "discount", "taxable_amount", "tax", "grand_total", "created_by", "created_at", "updated_at")


@admin.register(PurchaseReturn)
class PurchaseReturnAdmin(admin.ModelAdmin):
    list_display = ("purchase", "product", "quantity", "amount", "reason", "return_date", "created_by")
    readonly_fields = ("purchase", "product", "quantity", "amount", "reason", "return_date", "created_by", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False