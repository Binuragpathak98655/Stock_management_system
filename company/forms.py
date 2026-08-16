from django import forms

from .models import Company, FinancialYear
from .nepali_calendar import bs_to_ad, parse_bs_date


class BootstrapMixin:
    def apply_bootstrap(self):
        for field in self.fields.values(): # type: ignore
            attrs = field.widget.attrs
            widget_class = attrs.get("class", "")
            if "form-control" not in widget_class and not isinstance(field.widget, forms.CheckboxInput):
                attrs["class"] = f"{widget_class} form-control".strip()
            if isinstance(field.widget, forms.CheckboxInput):
                attrs["class"] = f"{widget_class} form-check-input".strip()


class CompanyForm(BootstrapMixin, forms.ModelForm):
    country = forms.CharField(required=False, max_length=100)
    currency = forms.CharField(required=False, max_length=10)

    class Meta:
        model = Company
        fields = [
            "name",
            "short_name",
            "business_name",
            "city",
            "province",
            "country",
            "address",
            "mobile",
            "phone",
            "email",
            "pan_vat",
            "vat_number",
            "registration_no",
            "financial_year_start",
            "books_beginning_from",
            "currency",
            "default_vat_rate",
            "invoice_prefix",
            "is_vat_registered",
            "vat_enabled",
            "allow_negative_stock",
            "inventory_enabled",
            "accounting_enabled",
            "quantity_decimal_places",
            "amount_decimal_places",
            "terms_and_conditions",
            "authorized_signatory_name",
            "authorized_signatory_designation",
            "signature_image",
            "stamp_image",
            "is_default",
            "is_active",
        ]
        widgets = {
            "default_vat_rate": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "terms_and_conditions": forms.Textarea(attrs={"rows": 4}),
            "financial_year_start": forms.TextInput(attrs={"placeholder": "e.g. 2082-04-01 (BS) or 2025-07-16"}),
            "books_beginning_from": forms.TextInput(attrs={"placeholder": "e.g. 2082-04-01 (BS) or 2025-07-16"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_bootstrap()


class FinancialYearForm(BootstrapMixin, forms.ModelForm):
    start_date_bs_input = forms.CharField(
        label="Start date (BS)",
        required=False,
        help_text="Bikram Sambat date as YYYY-MM-DD, e.g. 2082-04-01 (Shrawan 1, 2082).",
    )
    end_date_bs_input = forms.CharField(
        label="End date (BS)",
        required=False,
        help_text="Bikram Sambat date as YYYY-MM-DD, e.g. 2083-03-31 (Ashadh end, 2083).",
    )

    class Meta:
        model = FinancialYear
        fields = ["company", "name", "start_date_bs_input", "end_date_bs_input", "is_active", "is_closed"]
        widgets = {"company": forms.Select(attrs={"class": "form-select"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.start_date_bs:
            self.fields["start_date_bs_input"].initial = self.instance.start_date_bs
        if self.instance.pk and self.instance.end_date_bs:
            self.fields["end_date_bs_input"].initial = self.instance.end_date_bs
        self.apply_bootstrap()

    def clean(self):
        cleaned = super().clean()
        start_raw = (cleaned.get("start_date_bs_input") or "").strip()
        end_raw = (cleaned.get("end_date_bs_input") or "").strip()
        company = cleaned.get("company")
        if not company:
            raise forms.ValidationError("Select a company.")
        try:
            start_bs = parse_bs_date(start_raw)
            cleaned["start_date"] = bs_to_ad(*start_bs)
        except ValueError as exc:
            self.add_error("start_date_bs_input", str(exc))
            return cleaned
        try:
            end_bs = parse_bs_date(end_raw)
            cleaned["end_date"] = bs_to_ad(*end_bs)
        except ValueError as exc:
            self.add_error("end_date_bs_input", str(exc))
            return cleaned
        if cleaned["start_date"] > cleaned["end_date"]:
            self.add_error("end_date_bs_input", "End date must be on or after the start date.")
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.start_date = self.cleaned_data["start_date"]
        instance.end_date = self.cleaned_data["end_date"]
        if commit:
            instance.save()
        return instance


class YearSelectorForm(forms.Form):
    financial_year = forms.ModelChoiceField(queryset=FinancialYear.objects.none())

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        if company is not None:
            self.fields["financial_year"].queryset = FinancialYear.objects.filter(company=company) # type: ignore
        self.fields["financial_year"].widget.attrs["class"] = "form-select form-select-sm"