from django import forms

from products.models import Product

from .models import StockAdjustment, StockTransfer, StockTransferItem, Warehouse
from .services import create_stock_transaction


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-check-input"})


class StockAdjustmentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = StockAdjustment
        fields = ["product", "adjustment_type", "quantity", "transaction_date", "reason"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"min": 0.001, "step": "0.001"}),
            "transaction_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {"adjustment_type": "Adjustment type", "transaction_date": "Transaction Date"}

    def clean_quantity(self):
        qty = self.cleaned_data["quantity"]
        if qty <= 0:
            raise forms.ValidationError("Quantity must be greater than zero.")
        return qty


class StockTransferForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = StockTransfer
        fields = ["from_warehouse", "to_warehouse", "transfer_date", "note"]
        widgets = {
            "transfer_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {"transfer_date": "Transaction Date"}

    def clean(self):
        data = super().clean()
        if data.get("from_warehouse") and data.get("to_warehouse") and data["from_warehouse"] == data["to_warehouse"]:
            raise forms.ValidationError("From and To warehouse cannot be the same.")
        return data


class WarehouseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Warehouse
        fields = ["name", "address"]