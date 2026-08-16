from decimal import Decimal

from django.conf import settings
from django.db import models

from .nepali_calendar import ad_to_bs, bs_to_str


class Company(models.Model):
    """Multi-company-ready master record. One company is the default/active."""

    name = models.CharField(max_length=200)
    short_name = models.CharField(max_length=50, blank=True, help_text="Shown in the header")
    business_name = models.CharField(max_length=255, blank=True, help_text="Registered business name (if different)")
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    province = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="Nepal")
    phone = models.CharField(max_length=50, blank=True)
    mobile = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    pan_vat = models.CharField("PAN / VAT No", max_length=50, blank=True)
    vat_number = models.CharField("VAT Number", max_length=50, blank=True)
    registration_no = models.CharField("Registration No", max_length=100, blank=True)
    default_vat_rate = models.DecimalField("Default VAT (%)", max_digits=5, decimal_places=2, blank=True, default=Decimal("13"))
    vat_enabled = models.BooleanField(default=True)
    invoice_prefix = models.CharField(max_length=20, blank=True, help_text="e.g. INV- (empty keeps the default SAL-/PUR- numbering)")
    is_vat_registered = models.BooleanField(default=True, help_text="VAT-registered companies print << TAX INVOICE >>")
    financial_year_start = models.DateField(null=True, blank=True, help_text="Financial year begins (BS start, e.g. 2082-04-01)")
    books_beginning_from = models.DateField(null=True, blank=True, help_text="Books begin from this date")
    currency = models.CharField(max_length=10, default="NPR")
    allow_negative_stock = models.BooleanField(default=False)
    inventory_enabled = models.BooleanField(default=True)
    accounting_enabled = models.BooleanField(default=True)
    quantity_decimal_places = models.PositiveSmallIntegerField(default=3, blank=True)
    amount_decimal_places = models.PositiveSmallIntegerField(default=2, blank=True)
    terms_and_conditions = models.TextField(blank=True, help_text="Printed at the bottom of every invoice")
    authorized_signatory_name = models.CharField(max_length=100, blank=True)
    authorized_signatory_designation = models.CharField(max_length=100, blank=True)
    signature_image = models.ImageField(upload_to="company/signatures/", blank=True, null=True)
    stamp_image = models.ImageField(upload_to="company/stamps/", blank=True, null=True)
    is_default = models.BooleanField(
        default=False,
        help_text="The default company is selected for new users automatically.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Companies"
        constraints = [
            models.UniqueConstraint(
                fields=["is_default"],
                condition=models.Q(is_default=True),
                name="unique_default_company",
            )
        ]

    def __str__(self):
        return self.short_name or self.name

    def save(self, *args, **kwargs):
        if self.is_default:
            Company.objects.filter(is_default=True).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)


class CompanyMembership(models.Model):
    """A user's access to a company (Tally-style multi-company membership).

    A user may belong to many companies with a different role in each.
    Business data is isolated per company; membership decides which
    companies a user may open.
    """

    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        ADMIN = "ADMIN", "Administrator"
        MANAGER = "MANAGER", "Manager"
        STAFF = "STAFF", "Staff"
        VIEWER = "VIEWER", "Viewer"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="company_memberships")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STAFF)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["company__name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "company"], name="unique_user_company"),
        ]

    def __str__(self):
        return f"{self.user.username} @ {self.company.name} ({self.Role(self.role).label})"


class FinancialYear(models.Model):
    """Fiscal year for a company, stored in AD with computed BS bounds.

    Nepal fiscal years run Shrawan 1 to Ashadh end (e.g. FY 2082/83 =
    Shrawan 1, 2082 .. Ashadh 31, 2083). Only one year per company may be
    active at a time; closed years reject new transactions.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="financial_years")
    name = models.CharField(max_length=50, help_text="e.g. 2082/83")
    start_date = models.DateField(verbose_name="Start date (AD)")
    end_date = models.DateField(verbose_name="End date (AD)")
    start_date_bs = models.CharField(max_length=10, blank=True, editable=False, help_text="Auto: start date in BS (YYYY-MM-DD)")
    end_date_bs = models.CharField(max_length=10, blank=True, editable=False, help_text="Auto: end date in BS (YYYY-MM-DD)")
    is_active = models.BooleanField(
        default=False,
        help_text="The active year for new transactions. Only one per company.",
    )
    is_closed = models.BooleanField(default=False, help_text="Closed years reject new transactions.")
    closed_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["company"],
                condition=models.Q(is_active=True),
                name="one_active_financial_year_per_company",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="financial_year_dates_valid",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.company.short_name or self.company.name})"

    def save(self, *args, **kwargs):
        if self.is_active:
            FinancialYear.objects.filter(company=self.company, is_active=True).exclude(pk=self.pk).update(is_active=False)
        if self.start_date:
            self.start_date_bs = bs_to_str(*ad_to_bs(self.start_date))
        if self.end_date:
            self.end_date_bs = bs_to_str(*ad_to_bs(self.end_date))
        super().save(*args, **kwargs)

    def contains(self, ad_date):
        return self.start_date <= ad_date <= self.end_date

    @property
    def is_open(self):
        return self.is_active and not self.is_closed