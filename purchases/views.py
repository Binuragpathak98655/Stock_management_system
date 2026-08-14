from decimal import Decimal
import json

from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from products.models import Product
from suppliers.models import Supplier

from .forms import PurchaseForm, PurchasePaymentForm, PurchaseReturnForm
from .models import Purchase
from .services import create_purchase, create_purchase_return, delete_purchase, record_purchase_payment


@login_required
def purchase_list(request):
    q = request.GET.get("q", "").strip()
    supplier_id = request.GET.get("supplier", "")
    status = request.GET.get("status", "").strip()
    purchases = Purchase.objects.select_related("supplier", "created_by").prefetch_related("items__product")
    if q:
        purchases = purchases.filter(invoice_no__icontains=q)
    if supplier_id:
        purchases = purchases.filter(supplier_id=supplier_id)
    if status in (Purchase.PaymentStatus.PAID, Purchase.PaymentStatus.PARTIAL, Purchase.PaymentStatus.UNPAID):
        purchases = purchases.filter(payment_status=status)
    return render(
        request,
        "purchases/purchase_list.html",
        {"purchases": purchases, "suppliers": Supplier.objects.all(), "q": q, "supplier_id": supplier_id, "status": status, "active_menu": "purchases"},
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_create(request):
    products_json = json.dumps(
        [
            {"id": p.pk, "name": p.name, "sellingPrice": float(p.purchase_price), "stock": float(p.current_stock)}
            for p in Product.objects.filter(is_active=True)
        ]
    )
    if request.method == "POST":
        form = PurchaseForm(request.POST)
        product_ids = request.POST.getlist("product_id[]")
        quantities = request.POST.getlist("quantity[]")
        rates = request.POST.getlist("unit_price[]")
        items = []
        invalid = False
        for pid, qty, rate in zip(product_ids, quantities, rates):
            if not pid:
                continue
            product = Product.objects.filter(pk=pid, is_active=True).first()
            if not product:
                messages.error(request, f"Invalid product selected (id {pid}).")
                invalid = True
                break
            try:
                qty_d = Decimal(qty)
                rate_d = Decimal(rate)
            except (TypeError, ValueError):
                messages.error(request, f"Invalid quantity/rate for {product.name}.")
                invalid = True
                break
            if qty_d <= 0:
                messages.error(request, f"Quantity must be positive for {product.name}.")
                invalid = True
                break
            items.append({"product": product, "quantity": qty_d, "unit_price": rate_d})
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
                )
            except Exception as exc:
                messages.error(request, f"Failed to save purchase: {exc}")
                return render(request, "purchases/purchase_form.html", {"form": form, "title": "New Purchase", "active_menu": "purchases", "products_json": products_json})
            messages.success(request, f"Purchase {purchase.invoice_no} recorded. Stock updated.")
            return redirect("purchases:purchase_detail", pk=purchase.pk)
        messages.error(request, "Please add at least one item and fix the errors.")
    else:
        form = PurchaseForm()
    return render(request, "purchases/purchase_form.html", {"form": form, "title": "New Purchase", "active_menu": "purchases", "products_json": products_json})


@login_required
def purchase_detail(request, pk):
    purchase = get_object_or_404(Purchase.objects.select_related("supplier", "created_by").prefetch_related("items__product", "returns__product"), pk=pk)
    return render(request, "purchases/purchase_detail.html", {"purchase": purchase, "active_menu": "purchases"})


@login_required
def purchase_invoice(request, pk):
    purchase = get_object_or_404(Purchase.objects.select_related("supplier").prefetch_related("items__product"), pk=pk)
    return render(request, "purchases/purchase_invoice.html", {"purchase": purchase})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_pay(request, pk):
    purchase = get_object_or_404(Purchase, pk=pk)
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
    purchase = get_object_or_404(Purchase.objects.prefetch_related("items__product", "returns"), pk=pk)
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
    purchase = get_object_or_404(Purchase, pk=pk)
    if request.method == "POST":
        delete_purchase(purchase)
        messages.success(request, "Purchase deleted and stock reversed.")
        return redirect("purchases:purchase_list")
    return render(request, "confirm_delete.html", {"object": purchase, "title": f"Delete Purchase {purchase.invoice_no}", "cancel_url": reverse_lazy("purchases:purchase_detail", args=[purchase.pk]), "active_menu": "purchases"})