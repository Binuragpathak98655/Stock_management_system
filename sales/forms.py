from decimal import Decimal

from django import forms

from customers.models import Customer, CustomerPayment
from products.models import Product

from .models import Sale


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
        fields = [
            "customer",
            "sale_type",
            "sale_date",
            "invoice_time",
            "party_pan",
            "reference_number",
            "payment_mode",
            "discount",
            "tax_rate",
            "paid_amount",
            "terms",
            "note",
        ]
        widgets = {
            "sale_date": forms.DateInput(attrs={"type": "date"}),
            "invoice_time": forms.TextInput(attrs={"placeholder": "06:39 PM"}),
            "discount": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "tax_rate": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "paid_amount": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "terms": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and self.fields["tax_rate"].initial is None:
            self.fields["tax_rate"].initial = "13.00"

    def clean(self):
        data = super().clean()
        if data.get("paid_amount") is not None and data["paid_amount"] < 0:
            self.add_error("paid_amount", "Cannot be negative.")
        return data


class SaleReturnForm(BootstrapMixin, forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none(), label="Product to return")
    quantity = forms.DecimalField(min_value=Decimal("0.001"), widget=forms.NumberInput(attrs={"min": 0.001, "step": 0.001}))
    reason = forms.CharField(max_length=255)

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
        already_returned = sum(r.quantity for r in item.return_items.all()) if item else 0
        remaining = sold_qty - already_returned
        if qty > remaining:
            raise forms.ValidationError(f"Cannot return more than the remaining returnable quantity ({remaining}).")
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