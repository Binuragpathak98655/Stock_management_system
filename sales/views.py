from decimal import Decimal

from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from customers.models import Customer
from products.models import Product
from billing.services import apply_bs_date_fallback

from .forms import SaleForm, SalePaymentForm, SaleReturnForm
from .models import Sale
from .services import (
    calculate_sale_totals,
    cancel_sale,
    create_sale,
    create_sale_return,
    delete_sale,
    post_sale,
    record_sale_payment,
)


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


@login_required
def sale_list(request):
    q = request.GET.get("q", "").strip()
    customer_id = request.GET.get("customer", "")
    status = request.GET.get("status", "").strip()
    sale_type = request.GET.get("sale_type", "").strip()
    payment_status = request.GET.get("payment_status", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    sales = _scoped(request, Sale.objects.select_related("customer", "created_by").prefetch_related("items__product"))
    if q:
        sales = sales.filter(invoice_no__icontains=q)
    if customer_id:
        sales = sales.filter(customer_id=customer_id)
    if status in Sale.Status.values:
        sales = sales.filter(status=status)
    if sale_type in Sale.SaleType.values:
        sales = sales.filter(sale_type=sale_type)
    if payment_status in Sale.PaymentStatus.values:
        sales = sales.filter(payment_status=payment_status)
    if date_from:
        sales = sales.filter(sale_date__gte=date_from)
    if date_to:
        sales = sales.filter(sale_date__lte=date_to)

    return render(
        request,
        "sales/sale_list.html",
        {
            "sales": sales,
            "customers": _scoped(request, Customer.objects.filter(is_active=True)),
            "q": q,
            "customer_id": customer_id,
            "status": status,
            "sale_type": sale_type,
            "payment_status": payment_status,
            "date_from": date_from,
            "date_to": date_to,
            "status_choices": Sale.Status.choices,
            "sale_type_choices": Sale.SaleType.choices,
            "payment_status_choices": Sale.PaymentStatus.choices,
            "active_menu": "sales",
        },
    )


def _products_json(request):
    products = _scoped(request, Product.objects.select_related("unit", "package_unit").filter(is_active=True))
    return [
        {
            "id": p.pk,
            "name": p.name,
            "description": p.description or p.name,
            "sku": p.sku,
            "barcode": p.barcode,
            "hsCode": p.hs_code or "",
            "sellingPrice": float(p.selling_price),
            "purchasePrice": float(p.purchase_price),
            "stock": float(p.current_stock),
            "unit": p.unit.short_name or p.unit.name,
            "pkgUnit": p.package_unit.short_name if p.package_unit_id else "",
            "pkgSize": p.package_size or "",
            "search": " ".join(filter(None, [p.name, p.sku, p.barcode, p.hs_code])),
        }
        for p in products
    ]


def _parties_json(request):
    from customers.models import Customer

    return [
        {"id": c.pk, "name": c.name, "pan": c.pan_vat_number or ""}
        for c in _scoped(request, Customer.objects.filter(is_active=True))
    ]


def _parse_items(request, form):
    """Parse the dynamic item rows from the POST body into validated dicts.

    Returns (items, error_message). Item rows carry product_id[], quantity[],
    unit_price[], discount_percent[], vat_rate[], hs_code[], description[],
    unit[], package_quantity[], package_unit[] arrays.
    """
    product_ids = request.POST.getlist("product_id[]")
    quantities = request.POST.getlist("quantity[]")
    rates = request.POST.getlist("unit_price[]")
    disc_pcts = request.POST.getlist("discount_percent[]")
    vat_rates = request.POST.getlist("vat_rate[]")
    hs_codes = request.POST.getlist("hs_code[]")
    descriptions = request.POST.getlist("description[]")
    units = request.POST.getlist("unit[]")
    package_quantities = request.POST.getlist("package_quantity[]")
    package_units = request.POST.getlist("package_unit[]")
    items = []
    for i, pid in enumerate(product_ids):
        if not pid:
            continue
        product = _scoped(request, Product.objects.filter(pk=pid, is_active=True)).first()
        if not product:
            return [], f"Invalid product selected (id {pid})."
        try:
            qty_d = Decimal(quantities[i])
            rate_d = Decimal(rates[i])
            disc_d = Decimal(disc_pcts[i] or 0)
            vat_d = Decimal(vat_rates[i] or 0)
        except (TypeError, ValueError, IndexError):
            return [], f"Invalid quantity/rate for {product.name}."
        if qty_d <= 0:
            return [], f"Quantity must be positive for {product.name}."
        if rate_d < 0:
            return [], f"Unit price cannot be negative for {product.name}."
        if not (0 <= disc_d <= 100):
            return [], f"Discount % must be between 0 and 100 for {product.name}."
        if vat_d < 0:
            return [], f"VAT % cannot be negative for {product.name}."
        try:
            pkg_qty_d = Decimal(package_quantities[i] or 0)
        except (TypeError, ValueError, IndexError):
            pkg_qty_d = Decimal("0")
        items.append(
            {
                "product": product,
                "quantity": qty_d,
                "unit_price": rate_d,
                "discount_percent": disc_d,
                "vat_rate": vat_d,
                "hs_code": hs_codes[i] if i < len(hs_codes) else "",
                "description": descriptions[i] if i < len(descriptions) else "",
                "unit": units[i] if i < len(units) else "",
                "package_quantity": pkg_qty_d,
                "package_unit": package_units[i] if i < len(package_units) else "",
            }
        )
    return items, ""


@role_required("ADMIN", "MANAGER", "STAFF")
def sale_create(request):
    products_json = _products_json(request)
    parties_json = _parties_json(request)
    if request.method == "POST":
        request.POST = apply_bs_date_fallback(request.POST, "sale_date", "sale_date_bs")
        form = SaleForm(request.POST)
        items, err = _parse_items(request, form)
        if err:
            messages.error(request, err)
            return render(request, "sales/sale_form.html", {"form": form, "title": "New Sale", "active_menu": "sales", "products_json": products_json, "parties_json": parties_json})
        action = request.POST.get("action", "draft")
        if form.is_valid() and items:
            try:
                sale = create_sale(
                    request,
                    form.cleaned_data["customer"],
                    form.cleaned_data["sale_date"],
                    items,
                    sale_type=form.cleaned_data["sale_type"],
                    discount=form.cleaned_data["discount"],
                    tax_rate=form.cleaned_data["tax_rate"],
                    paid_amount=form.cleaned_data["paid_amount"],
                    note=form.cleaned_data["note"],
                    payment_mode=form.cleaned_data["payment_mode"],
                    party_pan=form.cleaned_data["party_pan"],
                    reference_number=form.cleaned_data["reference_number"],
                    terms=form.cleaned_data["terms"],
                    invoice_time=form.cleaned_data["invoice_time"],
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, "sales/sale_form.html", {"form": form, "title": "New Sale", "active_menu": "sales", "products_json": products_json, "parties_json": parties_json})
            if action == "post" and request.user.role in ("ADMIN", "MANAGER"):
                try:
                    post_sale(sale, created_by=request.user)
                except ValueError as exc:
                    messages.error(request, str(exc))
                    return redirect("sales:sale_detail", pk=sale.pk)
                messages.success(request, f"Sale {sale.invoice_no} posted. Stock deducted.")
            else:
                if action == "post":
                    messages.warning(request, f"Draft {sale.invoice_no} saved. Only managers/admin can post sales.")
                else:
                    messages.success(request, f"Draft {sale.invoice_no} saved. Post it to deduct stock.")
            return redirect("sales:sale_detail", pk=sale.pk)
        messages.error(request, "Please add at least one item and fix the errors.")
    else:
        form = SaleForm()
    return render(request, "sales/sale_form.html", {"form": form, "title": "New Sale", "active_menu": "sales", "products_json": products_json, "parties_json": parties_json})


@role_required("ADMIN", "MANAGER")
def sale_post(request, pk):
    sale = get_object_or_404(_scoped(request, Sale.objects.all()), pk=pk)
    if request.method == "POST":
        try:
            post_sale(sale, created_by=request.user)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("sales:sale_detail", pk=sale.pk)
        messages.success(request, f"Sale {sale.invoice_no} posted. Stock deducted.")
        return redirect("sales:sale_detail", pk=sale.pk)
    return render(request, "sales/sale_post_confirm.html", {"sale": sale, "active_menu": "sales"})


@role_required("ADMIN", "MANAGER")
def sale_cancel(request, pk):
    sale = get_object_or_404(_scoped(request, Sale.objects.all()), pk=pk)
    if request.method == "POST":
        try:
            cancel_sale(sale, created_by=request.user)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("sales:sale_detail", pk=sale.pk)
        messages.success(request, f"Sale {sale.invoice_no} cancelled. Stock restored.")
        return redirect("sales:sale_detail", pk=sale.pk)
    return render(request, "sales/sale_cancel_confirm.html", {"sale": sale, "active_menu": "sales"})


@login_required
def sale_detail(request, pk):
    sale = get_object_or_404(
        _scoped(request, Sale.objects.select_related("customer", "created_by").prefetch_related("items__product", "returns__items__product")),
        pk=pk,
    )
    return render(request, "sales/sale_detail.html", {"sale": sale, "active_menu": "sales"})


@login_required
def sale_invoice(request, pk):
    sale = get_object_or_404(_scoped(request, Sale.objects.select_related("customer", "company").prefetch_related("items__product")), pk=pk)
    return render(
        request,
        "sales/sale_invoice.html",
        {"bill": sale, "back_url": reverse_lazy("sales:sale_detail", args=[sale.pk])},
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def sale_pay(request, pk):
    sale = get_object_or_404(_scoped(request, Sale.objects.all()), pk=pk)
    if request.method == "POST":
        form = SalePaymentForm(request.POST)
        if form.is_valid():
            try:
                record_sale_payment(
                    sale,
                    form.cleaned_data["amount"],
                    form.cleaned_data["payment_date"],
                    form.cleaned_data["payment_method"],
                    created_by=request.user,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("sales:sale_detail", pk=sale.pk)
            messages.success(request, "Payment received.")
            return redirect("sales:sale_detail", pk=sale.pk)
    else:
        form = SalePaymentForm()
    return render(request, "sales/sale_pay.html", {"form": form, "sale": sale, "active_menu": "sales"})


@role_required("ADMIN", "MANAGER")
def sale_return(request, pk):
    sale = get_object_or_404(_scoped(request, Sale.objects.prefetch_related("items__product", "returns__items")), pk=pk)
    if request.method == "POST":
        form = SaleReturnForm(sale, request.POST)
        if form.is_valid():
            try:
                ret = create_sale_return(
                    sale,
                    form.cleaned_data["product"],
                    form.cleaned_data["quantity"],
                    form.cleaned_data["reason"],
                    created_by=request.user,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("sales:sale_detail", pk=sale.pk)
            messages.success(request, f"{ret.grand_total} credited to {sale.customer.name}. Stock restored.")
            return redirect("sales:sale_detail", pk=sale.pk)
    else:
        form = SaleReturnForm(sale)
    return render(request, "sales/sale_return.html", {"form": form, "sale": sale, "active_menu": "sales"})


@role_required("ADMIN", "MANAGER")
def sale_delete(request, pk):
    sale = get_object_or_404(_scoped(request, Sale.objects.all()), pk=pk)
    if request.method == "POST":
        try:
            delete_sale(sale)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("sales:sale_detail", pk=sale.pk)
        messages.success(request, f"Draft {sale.invoice_no} deleted.")
        return redirect("sales:sale_list")
    return render(request, "confirm_delete.html", {"object": sale, "title": f"Delete Sale {sale.invoice_no}", "cancel_url": reverse_lazy("sales:sale_detail", args=[sale.pk]), "active_menu": "sales"})