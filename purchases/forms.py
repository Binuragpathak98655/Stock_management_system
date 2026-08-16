from django import forms
from products.models import Product
from suppliers.models import SupplierPayment

from .models import Purchase, PurchaseReturn


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-check-input"})


class PurchaseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Purchase
        fields = [
            "supplier",
            "reference_number",
            "purchase_date",
            "invoice_time",
            "party_pan",
            "payment_mode",
            "discount",
            "tax_rate",
            "paid_amount",
            "terms",
            "note",
        ]
        widgets = {
            "purchase_date": forms.DateInput(attrs={"type": "date"}),
            "invoice_time": forms.TextInput(attrs={"placeholder": "06:39 PM"}),
            "discount": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "tax_rate": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "paid_amount": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "terms": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {"tax_rate": "VAT (%)", "discount": "Discount", "reference_number": "Supplier Invoice No."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and self.fields["tax_rate"].initial is None:
            self.fields["tax_rate"].initial = "13.00"

    def clean(self):
        data = super().clean()
        if data.get("paid_amount") is not None and data.get("paid_amount") < 0:
            self.add_error("paid_amount", "Cannot be negative.")
        return data


class PurchaseReturnForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PurchaseReturn
        fields = ["product", "quantity", "reason"]
        widgets = {"quantity": forms.NumberInput(attrs={"min": 0.001, "step": "0.001"})}
        labels = {"product": "Product to return"}

    def __init__(self, purchase, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.purchase = purchase
        product_ids = purchase.items.values_list("product_id", flat=True)
        self.fields["product"].queryset = Product.objects.filter(id__in=product_ids)

    def clean_quantity(self):
        qty = self.cleaned_data["quantity"]
        if qty <= 0:
            raise forms.ValidationError("Quantity must be greater than zero.")
        product = self.cleaned_data.get("product")
        if not product:
            return qty
        item = self.purchase.items.filter(product=product).first()
        purchased_qty = item.quantity if item else 0
        already_returned = sum(
            r.quantity for r in self.purchase.returns.filter(product=product)
        )
        remaining = purchased_qty - already_returned
        if qty > remaining:
            raise forms.ValidationError(f"Cannot return more than the remaining purchased quantity ({remaining}).")
        return qty


class PurchasePaymentForm(BootstrapMixin, forms.Form):
    amount = forms.DecimalField(max_digits=14, decimal_places=2)
    payment_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    payment_method = forms.ChoiceField(choices=SupplierPayment.PAYMENT_METHODS)

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("Amount must be greater than zero.")
        return amount