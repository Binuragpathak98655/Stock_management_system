from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Unit(models.Model):
    name = models.CharField(max_length=50, unique=True)
    short_name = models.CharField(max_length=10, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.short_name or self.name


class Brand(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=50, unique=True, verbose_name="SKU / Code")
    barcode = models.CharField(max_length=100, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="products")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="products")
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    selling_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    min_stock = models.DecimalField(max_digits=12, decimal_places=3, default=0, verbose_name="Minimum stock level")
    opening_stock = models.DecimalField(max_digits=12, decimal_places=3, default=0, verbose_name="Opening stock")
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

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