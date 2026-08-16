from django.contrib import admin

from .models import Company, FinancialYear


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "short_name", "pan_vat", "is_default", "is_active")
    list_filter = ("is_default", "is_active")
    search_fields = ("name", "short_name", "pan_vat")


@admin.register(FinancialYear)
class FinancialYearAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "start_date_bs", "end_date_bs", "start_date", "end_date", "is_active", "is_closed")
    list_filter = ("company", "is_active", "is_closed")
    search_fields = ("name", "company__name")
    readonly_fields = ("start_date_bs", "end_date_bs", "closed_at")