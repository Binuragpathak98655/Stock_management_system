from django.contrib import admin

from .models import Expense


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "amount", "expense_date", "payment_method", "created_by")
    list_filter = ("category", "expense_date", "payment_method")
    search_fields = ("title", "category", "reference", "note")