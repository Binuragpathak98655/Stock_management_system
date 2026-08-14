from django import forms

from customers.models import Customer, CustomerPayment
from products.models import Product

from .models import Sale, SaleReturn


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-check-input"})


class SaleForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Sale
        fields = ["customer", "sale_date", "discount", "tax_rate", "paid_amount", "note"]
        widgets = {
            "sale_date": forms.DateInput(attrs={"type": "date"}),
            "discount": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "tax_rate": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "paid_amount": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
        }

    def clean(self):
        data = super().clean()
        if data.get("paid_amount") and data.get("paid_amount") < 0:
            self.add_error("paid_amount", "Cannot be negative.")
        return data


class SaleReturnForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = SaleReturn
        fields = ["product", "quantity", "reason"]
        widgets = {"quantity": forms.NumberInput(attrs={"min": 0.001, "step": "0.001"})}
        labels = {"product": "Product to return"}

    def __init__(self, sale, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sale = sale
        product_ids = sale.items.values_list("product_id", flat=True)
        self.fields["product"].queryset = Product.objects.filter(id__in=product_ids)

    def clean_quantity(self):
        qty = self.cleaned_data["quantity"]
        if qty <= 0:
            raise forms.ValidationError("Quantity must be greater than zero.")
        product = self.cleaned_data.get("product")
        if not product:
            return qty
        item = self.sale.items.filter(product=product).first()
        sold_qty = item.quantity if item else 0
        already_returned = sum(r.quantity for r in self.sale.returns.filter(product=product))
        remaining = sold_qty - already_returned
        if qty > remaining:
            raise forms.ValidationError(f"Cannot return more than the remaining sold quantity ({remaining}).")
        return qty


class SalePaymentForm(BootstrapMixin, forms.Form):
    amount = forms.DecimalField(max_digits=14, decimal_places=2)
    payment_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    payment_method = forms.ChoiceField(choices=CustomerPayment.PAYMENT_METHODS)

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("Amount must be greater than zero.")
        return amount