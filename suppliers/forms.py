from django import forms

from .models import Supplier, SupplierPayment


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-check-input"})


class SupplierForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            "name",
            "supplier_code",
            "business_name",
            "contact_person",
            "phone",
            "mobile",
            "email",
            "address",
            "pan_vat_number",
            "opening_balance",
            "credit_limit",
            "notes",
            "is_active",
        ]
        widgets = {
            "opening_balance": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "credit_limit": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
        }

    def clean_supplier_code(self):
        code = self.cleaned_data.get("supplier_code")
        if code:
            code = code.strip().upper()
            qs = Supplier.objects.filter(supplier_code=code)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("This supplier code is already in use.")
        return code


class SupplierPaymentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = SupplierPayment
        fields = ["amount", "payment_date", "payment_method", "reference", "note"]
        widgets = {"payment_date": forms.DateInput(attrs={"type": "date"})}

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("Payment amount must be greater than zero.")
        return amount