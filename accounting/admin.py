from django.contrib import admin

from .models import AccountGroup, LedgerAccount, Voucher, VoucherEntry


class LedgerAccountInline(admin.TabularInline):
    model = LedgerAccount
    extra = 0
    fields = ("code", "name", "group", "is_system")
    readonly_fields = ("code", "name", "is_system")


@admin.register(AccountGroup)
class AccountGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "group_type", "parent", "company")
    list_filter = ("group_type", "company")
    ordering = ("company", "name")
    inlines = [LedgerAccountInline]


@admin.register(LedgerAccount)
class LedgerAccountAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "group", "company", "is_system", "is_customer_ledger", "is_supplier_ledger")
    list_filter = ("company", "group__group_type", "is_system")
    search_fields = ("name", "code")


class VoucherEntryInline(admin.TabularInline):
    model = VoucherEntry
    extra = 0
    fields = ("ledger_account", "debit", "credit", "reference")
    readonly_fields = ("ledger_account", "debit", "credit", "reference")


@admin.register(Voucher)
class VoucherAdmin(admin.ModelAdmin):
    list_display = ("voucher_number", "voucher_type", "voucher_date", "company", "financial_year", "status", "narration")
    list_filter = ("voucher_type", "status", "company", "financial_year")
    search_fields = ("voucher_number", "reference_number", "narration")
    inlines = [VoucherEntryInline]