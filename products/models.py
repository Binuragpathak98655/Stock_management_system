from decimal import Decimal

from django.db import models

from company.services import get_default_company_id


class CompanyOwned(models.Model):
    """Abstract base: every master record belongs to exactly one company."""

    company = models.ForeignKey(
        "company.Company",
        on_delete=models.PROTECT,
        related_name="%(class)ss",
        default=get_default_company_id,
    )

    class Meta:
        abstract = True


class Category(CompanyOwned):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_category_per_company"),
        ]

    def __str__(self):
        return self.name


class Unit(CompanyOwned):
    name = models.CharField(max_length=50)
    short_name = models.CharField(max_length=10, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_unit_per_company"),
        ]

    def __str__(self):
        return self.short_name or self.name


class Brand(CompanyOwned):
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_brand_per_company"),
        ]

    def __str__(self):
        return self.name


class Product(CompanyOwned):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, help_text="Invoice description (falls back to name)")
    sku = models.CharField(max_length=50, verbose_name="SKU / Code")
    barcode = models.CharField(max_length=100, blank=True)
    hs_code = models.CharField(max_length=50, blank=True, verbose_name="HS Code")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="products")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="products")
    package_unit = models.ForeignKey(
        Unit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Package unit"
    )
    package_size = models.CharField(max_length=50, blank=True, verbose_name="Package size", help_text="e.g. 12 Btls")
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    selling_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    min_stock = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0"), verbose_name="Minimum stock level")
    opening_stock = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0"), verbose_name="Opening stock")
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "sku"], name="unique_sku_per_company"),
        ]

    def __str__(self):
        return self.name

    @property
    def current_stock(self):
        from inventory.models import StockTransaction

        return StockTransaction.stock_for(self)

    @property
    def is_low_stock(self):
        if self.opening_stock > 0:
            return self.current_stock <= self.min_stock and self.current_stock > 0
        return self.current_stock <= self.min_stock and self.current_stock > 0

    @property
    def is_out_of_stock(self):
        return self.current_stock <= 0

    @property
    def stock_value(self):
        return self.current_stock * self.purchase_price

    @property
    def low_stock(self):
        return self.is_low_stock or self.is_out_of_stock

    @classmethod
    def visible(cls):
        return cls.objects.filter(is_active=True)


class UnitConversion(models.Model):
    """Optional package conversion (e.g. 1 Case = 12 Bottles).

    Stored for future package math. Invoices always keep the explicitly
    entered package quantity — historical invoices are never recalculated
    from conversion settings.
    """

    from_unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="conversions_from")
    to_unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="conversions_to")
    conversion_factor = models.DecimalField(max_digits=14, decimal_places=4)

    class Meta:
        ordering = ["from_unit", "to_unit"]
        constraints = [
            models.UniqueConstraint(fields=["from_unit", "to_unit"], name="unique_unit_conversion"),
            models.CheckConstraint(condition=models.Q(conversion_factor__gt=0), name="unit_conversion_factor_positive"),
        ]

    def __str__(self):
        return f"1 {self.from_unit} = {self.conversion_factor} {self.to_unit}"