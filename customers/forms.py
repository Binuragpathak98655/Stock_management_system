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
        fields = [
            "name",
            "customer_type",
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

    def clean_opening_balance(self):
        value = self.cleaned_data["opening_balance"]
        if value < 0:
            raise forms.ValidationError("Opening balance cannot be negative.")
        return value

    def clean_credit_limit(self):
        value = self.cleaned_data["credit_limit"]
        if value < 0:
            raise forms.ValidationError("Credit limit cannot be negative.")
        return value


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