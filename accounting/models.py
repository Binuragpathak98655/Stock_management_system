"""Double-entry accounting models (Tally-style).

Chart of accounts (AccountGroup -> LedgerAccount) and vouchers
(Voucher -> VoucherEntry). Every posted voucher MUST balance
(total debit == total credit); enforcement lives in accounting.services.

Financial amounts are ALWAYS DecimalField — never float.
"""
from django.db import models

from accounts.models import User
from company.services import get_default_company_id


class AccountGroup(models.Model):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    EQUITY = "EQUITY"
    INCOME = "INCOME"
    EXPENSE = "EXPENSE"

    GROUP_TYPES = [
        (ASSET, "Asset"),
        (LIABILITY, "Liability"),
        (EQUITY, "Equity"),
        (INCOME, "Income"),
        (EXPENSE, "Expense"),
    ]

    company = models.ForeignKey(
        "company.Company", on_delete=models.PROTECT, related_name="account_groups", default=get_default_company_id
    )
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="children"
    )
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20, blank=True)
    group_type = models.CharField(max_length=20, choices=GROUP_TYPES)
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["group_type", "name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "parent", "name"], name="unique_account_group_name"),
        ]

    def __str__(self):
        return self.name


class LedgerAccount(models.Model):
    DR = "DR"
    CR = "CR"
    BALANCE_TYPES = [(DR, "Debit"), (CR, "Credit")]

    company = models.ForeignKey(
        "company.Company", on_delete=models.PROTECT, related_name="ledger_accounts", default=get_default_company_id
    )
    group = models.ForeignKey(AccountGroup, on_delete=models.PROTECT, related_name="ledger_accounts")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    opening_balance = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    opening_balance_type = models.CharField(max_length=2, choices=BALANCE_TYPES, default=DR)
    credit_limit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    is_customer_ledger = models.BooleanField(default=False)
    is_supplier_ledger = models.BooleanField(default=False)
    is_cash = models.BooleanField(default=False)
    is_bank = models.BooleanField(default=False)
    is_inventory = models.BooleanField(default=False)
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="unique_ledger_code_per_company"),
            models.UniqueConstraint(fields=["company", "name"], name="unique_ledger_name_per_company"),
        ]

    def __str__(self):
        return f"{self.code} {self.name}".strip()

    @property
    def account_type(self):
        return self.group.group_type


class Voucher(models.Model):
    RECEIPT = "RECEIPT"
    PAYMENT = "PAYMENT"
    CONTRA = "CONTRA"
    JOURNAL = "JOURNAL"
    SALES = "SALES"
    PURCHASE = "PURCHASE"
    SALES_RETURN = "SALES_RETURN"
    PURCHASE_RETURN = "PURCHASE_RETURN"
    STOCK_JOURNAL = "STOCK_JOURNAL"

    VOUCHER_TYPES = [
        (RECEIPT, "Receipt"),
        (PAYMENT, "Payment"),
        (CONTRA, "Contra"),
        (JOURNAL, "Journal"),
        (SALES, "Sales"),
        (PURCHASE, "Purchase"),
        (SALES_RETURN, "Sales Return"),
        (PURCHASE_RETURN, "Purchase Return"),
        (STOCK_JOURNAL, "Stock Journal"),
    ]

    DRAFT = "DRAFT"
    POSTED = "POSTED"
    CANCELLED = "CANCELLED"
    STATUSES = [(DRAFT, "Draft"), (POSTED, "Posted"), (CANCELLED, "Cancelled")]

    company = models.ForeignKey(
        "company.Company", on_delete=models.PROTECT, related_name="vouchers", default=get_default_company_id
    )
    financial_year = models.ForeignKey(
        "company.FinancialYear", on_delete=models.SET_NULL, null=True, blank=True, related_name="vouchers"
    )
    voucher_number = models.CharField(max_length=50)
    voucher_type = models.CharField(max_length=20, choices=VOUCHER_TYPES)
    voucher_date = models.DateField(db_index=True)
    reference_number = models.CharField(max_length=100, blank=True)
    narration = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default=DRAFT)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-voucher_date", "-id"]
        indexes = [models.Index(fields=["company", "voucher_date"])]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "financial_year", "voucher_number"],
                name="unique_voucher_number_per_company_year",
            ),
        ]

    def __str__(self):
        return f"{self.voucher_number} ({self.get_voucher_type_display()})"

    @property
    def total_debit(self):
        return sum(e.debit for e in self.entries.all()) or 0

    @property
    def total_credit(self):
        return sum(e.credit for e in self.entries.all()) or 0


class VoucherEntry(models.Model):
    voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name="entries")
    ledger_account = models.ForeignKey(
        LedgerAccount, on_delete=models.PROTECT, related_name="voucher_entries"
    )
    debit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    credit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    narration = models.CharField(max_length=255, blank=True)
    reference = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(debit__gte=0), name="voucher_entry_debit_non_negative"),
            models.CheckConstraint(condition=models.Q(credit__gte=0), name="voucher_entry_credit_non_negative"),
            models.CheckConstraint(
                condition=models.Q(debit=0) | models.Q(credit=0),
                name="voucher_entry_no_double_side",
            ),
        ]

    def __str__(self):
        side = f"DR {self.debit}" if self.debit else f"CR {self.credit}"
        return f"{self.ledger_account} {side}"