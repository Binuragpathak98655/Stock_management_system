from django import forms

from .models import Brand, Category, Product, Unit


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():  # type: ignore
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-check-input"})


class CategoryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]


class UnitForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Unit
        fields = ["name", "short_name"]


class BrandForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Brand
        fields = ["name"]


class ProductForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name",
            "description",
            "sku",
            "barcode",
            "hs_code",
            "category",
            "brand",
            "unit",
            "package_unit",
            "package_size",
            "purchase_price",
            "selling_price",
            "min_stock",
            "opening_stock",
            "image",
            "is_active",
        ]
        widgets = {
            "opening_stock": forms.NumberInput(attrs={"min": 0, "step": "0.001"}),
            "min_stock": forms.NumberInput(attrs={"min": 0, "step": "0.001"}),
            "purchase_price": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "selling_price": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "description": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_sku(self):
        sku = self.cleaned_data["sku"].strip().upper()
        qs = Product.objects.filter(sku__iexact=sku)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A product with this SKU already exists.")
        return sku