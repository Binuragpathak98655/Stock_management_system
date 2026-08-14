from django import forms

from .models import Customer, CustomerPayment


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-check-input"})


class CustomerForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["name", "company", "contact_person", "phone", "email", "address", "opening_balance", "is_active"]


class CustomerPaymentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = CustomerPayment
        fields = ["amount", "payment_date", "payment_method", "reference", "note"]
        widgets = {"payment_date": forms.DateInput(attrs={"type": "date"})}

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("Payment amount must be greater than zero.")
        return amount