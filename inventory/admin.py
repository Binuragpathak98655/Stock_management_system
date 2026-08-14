from django.contrib import admin

from .models import StockAdjustment, StockTransaction, StockTransfer, StockTransferItem, Warehouse


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = ("product", "transaction_type", "quantity", "unit_cost", "note", "created_by", "created_at")
    list_filter = ("transaction_type", "created_at")
    search_fields = ("product__name", "product__sku", "note")


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    list_display = ("adjustment_no", "product", "adjustment_type", "quantity", "reason", "created_by", "created_at")
    list_filter = ("adjustment_type",)


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("name", "address")


@admin.register(StockTransfer)
class StockTransferAdmin(admin.ModelAdmin):
    list_display = ("transfer_no", "from_warehouse", "to_warehouse", "transfer_date", "created_by")


@admin.register(StockTransferItem)
class StockTransferItemAdmin(admin.ModelAdmin):
    list_display = ("transfer", "product", "quantity")