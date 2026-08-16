from decimal import Decimal

from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from products.models import Product
from suppliers.models import Supplier

from .forms import PurchaseForm, PurchasePaymentForm, PurchaseReturnForm
from .models import Purchase
from billing.services import apply_bs_date_fallback
from .services import (
    cancel_purchase,
    create_purchase,
    create_purchase_return,
    delete_purchase,
    post_purchase,
    record_purchase_payment,
)


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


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
    from suppliers.models import Supplier

    return [
        {"id": s.pk, "name": s.name, "pan": s.pan_vat_number or ""}
        for s in _scoped(request, Supplier.objects.filter(is_active=True))
    ]


@login_required
def purchase_list(request):
    q = request.GET.get("q", "").strip()
    supplier_id = request.GET.get("supplier", "")
    status = request.GET.get("status", "").strip()
    payment_status = request.GET.get("payment_status", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    purchases = _scoped(request, Purchase.objects.select_related("supplier", "created_by").prefetch_related("items__product"))
    if q:
        purchases = purchases.filter(invoice_no__icontains=q) | purchases.filter(supplier__name__icontains=q)
    if supplier_id:
        purchases = purchases.filter(supplier_id=supplier_id)
    if status in Purchase.Status.values:
        purchases = purchases.filter(status=status)
    if payment_status in Purchase.PaymentStatus.values:
        purchases = purchases.filter(payment_status=payment_status)
    if date_from:
        purchases = purchases.filter(purchase_date__gte=date_from)
    if date_to:
        purchases = purchases.filter(purchase_date__lte=date_to)

    return render(
        request,
        "purchases/purchase_list.html",
        {
            "purchases": purchases,
            "suppliers": _scoped(request, Supplier.objects.all()),
            "q": q,
            "supplier_id": supplier_id,
            "status": status,
            "payment_status": payment_status,
            "date_from": date_from,
            "date_to": date_to,
            "active_menu": "purchases",
        },
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_create(request):
    products_json = _products_json(request)
    parties_json = _parties_json(request)
    if request.method == "POST":
        request.POST = apply_bs_date_fallback(request.POST, "purchase_date", "purchase_date_bs")
        form = PurchaseForm(request.POST)
        product_ids = request.POST.getlist("product_id[]")
        quantities = request.POST.getlist("quantity[]")
        rates = request.POST.getlist("unit_price[]")
        discount_pcts = request.POST.getlist("discount_percent[]")
        vat_rates = request.POST.getlist("vat_rate[]")
        hs_codes = request.POST.getlist("hs_code[]")
        descriptions = request.POST.getlist("description[]")
        units = request.POST.getlist("unit[]")
        package_quantities = request.POST.getlist("package_quantity[]")
        package_units = request.POST.getlist("package_unit[]")
        action = request.POST.get("action", "draft")
        items = []
        invalid = False
        for i, pid in enumerate(product_ids):
            if not pid:
                continue
            product = _scoped(request, Product.objects.filter(pk=pid, is_active=True)).first()
            if not product:
                messages.error(request, f"Invalid product selected (id {pid}).")
                invalid = True
                break
            try:
                qty_d = Decimal(quantities[i])
                rate_d = Decimal(rates[i])
                disc_d = Decimal(discount_pcts[i] or 0)
                vat_d = Decimal(vat_rates[i] or 0)
            except (TypeError, ValueError, IndexError):
                messages.error(request, f"Invalid quantity/rate for {product.name}.")
                invalid = True
                break
            if qty_d <= 0:
                messages.error(request, f"Quantity must be positive for {product.name}.")
                invalid = True
                break
            if not (0 <= disc_d <= 100):
                messages.error(request, f"Discount percent must be between 0 and 100 for {product.name}.")
                invalid = True
                break
            if vat_d < 0:
                messages.error(request, f"VAT rate cannot be negative for {product.name}.")
                invalid = True
                break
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
        if form.is_valid() and items and not invalid:
            try:
                purchase = create_purchase(
                    request,
                    form.cleaned_data["supplier"],
                    form.cleaned_data["purchase_date"],
                    items,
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
                if action == "post":
                    post_purchase(purchase, created_by=request.user)
                    messages.success(request, f"Purchase {purchase.invoice_no} posted. Stock updated.")
                else:
                    messages.success(request, f"Draft purchase {purchase.invoice_no} saved. Stock not affected.")
                return redirect("purchases:purchase_detail", pk=purchase.pk)
            except Exception as exc:
                messages.error(request, f"Failed to save purchase: {exc}")
                return render(request, "purchases/purchase_form.html", {"form": form, "title": "New Purchase", "active_menu": "purchases", "products_json": products_json, "parties_json": parties_json})
        messages.error(request, "Please add at least one item and fix the errors.")
    else:
        form = PurchaseForm()
    return render(request, "purchases/purchase_form.html", {"form": form, "title": "New Purchase", "active_menu": "purchases", "products_json": products_json, "parties_json": parties_json})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_edit(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.all()), pk=pk)
    if purchase.status != Purchase.Status.DRAFT:
        messages.warning(request, "Posted purchases are financial documents and cannot be edited.")
        return redirect("purchases:purchase_detail", pk=purchase.pk)
    messages.info(request, f"Editing {purchase.invoice_no} is not yet supported. Use a new purchase instead.")
    return redirect("purchases:purchase_detail", pk=purchase.pk)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_post(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.all()), pk=pk)
    if request.method != "POST":
        return redirect("purchases:purchase_detail", pk=pk)
    try:
        post_purchase(purchase, created_by=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("purchases:purchase_detail", pk=pk)
    messages.success(request, f"Purchase {purchase.invoice_no} posted. Stock updated.")
    return redirect("purchases:purchase_detail", pk=pk)


@role_required("ADMIN", "MANAGER")
def purchase_cancel(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.all()), pk=pk)
    if request.method == "POST":
        try:
            cancel_purchase(purchase, created_by=request.user)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("purchases:purchase_detail", pk=pk)
        messages.success(request, f"Purchase {purchase.invoice_no} cancelled. Stock reversed.")
        return redirect("purchases:purchase_detail", pk=pk)
    return render(
        request,
        "confirm_delete.html",
        {
            "object": purchase,
            "title": f"Cancel Purchase {purchase.invoice_no}",
            "warning": "Cancelling reverses the stock entries with a reversing transaction. Historical records are preserved.",
            "confirm_label": "Cancel Purchase",
            "cancel_url": reverse_lazy("purchases:purchase_detail", args=[purchase.pk]),
            "active_menu": "purchases",
        },
    )


@login_required
def purchase_detail(request, pk):
    purchase = get_object_or_404(
        _scoped(request, Purchase.objects.select_related("supplier", "created_by").prefetch_related("items__product", "returns__product")),
        pk=pk,
    )
    return render(request, "purchases/purchase_detail.html", {"purchase": purchase, "active_menu": "purchases"})


@login_required
def purchase_invoice(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.select_related("supplier", "company").prefetch_related("items__product")), pk=pk)
    return render(
        request,
        "purchases/purchase_invoice.html",
        {"bill": purchase, "back_url": reverse_lazy("purchases:purchase_detail", args=[purchase.pk])},
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_pay(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.all()), pk=pk)
    if request.method == "POST":
        form = PurchasePaymentForm(request.POST)
        if form.is_valid():
            try:
                record_purchase_payment(
                    purchase,
                    form.cleaned_data["amount"],
                    form.cleaned_data["payment_date"],
                    form.cleaned_data["payment_method"],
                    created_by=request.user,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("purchases:purchase_detail", pk=purchase.pk)
            messages.success(request, "Payment recorded.")
            return redirect("purchases:purchase_detail", pk=purchase.pk)
    else:
        form = PurchasePaymentForm()
    return render(request, "purchases/purchase_pay.html", {"form": form, "purchase": purchase, "active_menu": "purchases"})


@role_required("ADMIN", "MANAGER")
def purchase_return(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.prefetch_related("items__product", "returns")), pk=pk)
    if request.method == "POST":
        form = PurchaseReturnForm(purchase, request.POST)
        if form.is_valid():
            try:
                ret = create_purchase_return(
                    purchase,
                    form.cleaned_data["product"],
                    form.cleaned_data["quantity"],
                    form.cleaned_data["reason"],
                    created_by=request.user,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("purchases:purchase_detail", pk=purchase.pk)
            messages.success(request, f"{ret.product.name} returned. Stock updated.")
            return redirect("purchases:purchase_detail", pk=purchase.pk)
    else:
        form = PurchaseReturnForm(purchase)
    return render(request, "purchases/purchase_return.html", {"form": form, "purchase": purchase, "active_menu": "purchases"})


@role_required("ADMIN", "MANAGER")
def purchase_delete(request, pk):
    purchase = get_object_or_404(_scoped(request, Purchase.objects.all()), pk=pk)
    if request.method == "POST":
        try:
            delete_purchase(purchase)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("purchases:purchase_detail", pk=purchase.pk)
        messages.success(request, f"Draft {purchase.invoice_no} deleted.")
        return redirect("purchases:purchase_list")
    return render(
        request,
        "confirm_delete.html",
        {"object": purchase, "title": f"Delete Draft Purchase {purchase.invoice_no}", "cancel_url": reverse_lazy("purchases:purchase_detail", args=[purchase.pk]), "active_menu": "purchases"},
    )