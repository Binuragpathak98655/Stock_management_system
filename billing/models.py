"""Concurrency-safe sequential document numbering (Tally-style).

Every business document (invoice, return, receipt, payment, voucher,
transfer, adjustment, party code) gets its number from a DocumentSequence
row. Sequences are scoped to company + financial_year + document_type and
are locked with select_for_update() inside transaction.atomic() so two
concurrent requests can never produce the same number.
"""
from django.db import models


class DocumentSequence(models.Model):
    SALE = "SALE"
    PURCHASE = "PURCHASE"
    SALES_RETURN = "SALES_RETURN"
    PURCHASE_RETURN = "PURCHASE_RETURN"
    RECEIPT = "RECEIPT"
    PAYMENT = "PAYMENT"
    CONTRA = "CONTRA"
    JOURNAL = "JOURNAL"
    STOCK_TRANSFER = "STOCK_TRANSFER"
    STOCK_ADJUSTMENT = "STOCK_ADJUSTMENT"
    CUSTOMER = "CUSTOMER"
    SUPPLIER = "SUPPLIER"
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"

    DOCUMENT_TYPES = [
        (SALE, "Sales Invoice"),
        (PURCHASE, "Purchase Invoice"),
        (SALES_RETURN, "Sales Return"),
        (PURCHASE_RETURN, "Purchase Return"),
        (RECEIPT, "Receipt"),
        (PAYMENT, "Payment"),
        (CONTRA, "Contra"),
        (JOURNAL, "Journal"),
        (STOCK_TRANSFER, "Stock Transfer"),
        (STOCK_ADJUSTMENT, "Stock Adjustment"),
        (CUSTOMER, "Customer Code"),
        (SUPPLIER, "Supplier Code"),
        (EXPENSE, "Expense"),
        (INCOME, "Other Income"),
    ]

    company = models.ForeignKey(
        "company.Company", on_delete=models.CASCADE, related_name="document_sequences"
    )
    financial_year = models.ForeignKey(
        "company.FinancialYear",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="document_sequences",
    )
    document_type = models.CharField(max_length=30, choices=DOCUMENT_TYPES)
    prefix = models.CharField(max_length=20)
    digits = models.PositiveSmallIntegerField(default=4)
    next_number = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["company", "financial_year", "document_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "financial_year", "document_type"],
                name="unique_document_sequence_per_company_year_type",
            ),
        ]

    def __str__(self):
        scope = self.financial_year.name if self.financial_year else "all-years"
        return f"{self.document_type} {self.company_id} / {scope} -> {self.prefix}{self.next_number:0{self.digits}d}"
