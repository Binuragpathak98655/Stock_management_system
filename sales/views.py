from decimal import Decimal
import json

from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from customers.models import Customer
from inventory.models import StockTransaction
from products.models import Product

from .forms import SaleForm, SalePaymentForm, SaleReturnForm
from .models import Sale
from .services import create_sale, create_sale_return, delete_sale, record_sale_payment


@login_required
def sale_list(request):
    q = request.GET.get("q", "").strip()
    customer_id = request.GET.get("customer", "")
    status = request.GET.get("status", "").strip()
    sales = Sale.objects.select_related("customer", "created_by").prefetch_related("items__product")
    if q:
        sales = sales.filter(invoice_no__icontains=q)
    if customer_id:
        sales = sales.filter(customer_id=customer_id)
    if status in (Sale.PaymentStatus.PAID, Sale.PaymentStatus.PARTIAL, Sale.PaymentStatus.UNPAID):
        sales = sales.filter(payment_status=status)
    return render(
        request,
        "sales/sale_list.html",
        {"sales": sales, "customers": Customer.objects.all(), "q": q, "customer_id": customer_id, "status": status, "active_menu": "sales"},
    )


@role_required("ADMIN", "MANAGER", "STAFF")
def sale_create(request):
    products_json = json.dumps(
        [
            {"id": p.pk, "name": p.name, "sellingPrice": float(p.selling_price), "stock": float(p.current_stock)}
            for p in Product.objects.filter(is_active=True)
        ]
    )
    if request.method == "POST":
        form = SaleForm(request.POST)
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
            if qty_d > StockTransaction.stock_for(product):
                messages.error(request, f"Insufficient stock for {product.name} (available: {StockTransaction.stock_for(product)}).")
                invalid = True
                break
            items.append({"product": product, "quantity": qty_d, "unit_price": rate_d})
        if form.is_valid() and items and not invalid:
            try:
                sale = create_sale(
                    request,
                    form.cleaned_data["customer"],
                    form.cleaned_data["sale_date"],
                    items,
                    discount=form.cleaned_data["discount"],
                    tax_rate=form.cleaned_data["tax_rate"],
                    paid_amount=form.cleaned_data["paid_amount"],
                    note=form.cleaned_data["note"],
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, "sales/sale_form.html", {"form": form, "title": "New Sale", "active_menu": "sales", "products_json": products_json})
            messages.success(request, f"Sale {sale.invoice_no} recorded. Stock deducted.")
            return redirect("sales:sale_detail", pk=sale.pk)
        messages.error(request, "Please add at least one item and fix the errors.")
    else:
        form = SaleForm()
    return render(request, "sales/sale_form.html", {"form": form, "title": "New Sale", "active_menu": "sales", "products_json": products_json})


@login_required
def sale_detail(request, pk):
    sale = get_object_or_404(Sale.objects.select_related("customer", "created_by").prefetch_related("items__product", "returns__product"), pk=pk)
    return render(request, "sales/sale_detail.html", {"sale": sale, "active_menu": "sales"})


@login_required
def sale_invoice(request, pk):
    sale = get_object_or_404(Sale.objects.select_related("customer").prefetch_related("items__product"), pk=pk)
    return render(request, "sales/sale_invoice.html", {"sale": sale})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def sale_pay(request, pk):
    sale = get_object_or_404(Sale, pk=pk)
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


@role_required("ADMIN", "MANAGER", "STAFF")
def sale_return(request, pk):
    sale = get_object_or_404(Sale.objects.prefetch_related("items__product", "returns"), pk=pk)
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
            messages.success(request, f"{ret.product.name} returned. Stock restored.")
            return redirect("sales:sale_detail", pk=sale.pk)
    else:
        form = SaleReturnForm(sale)
    return render(request, "sales/sale_return.html", {"form": form, "sale": sale, "active_menu": "sales"})


@role_required("ADMIN", "MANAGER")
def sale_delete(request, pk):
    sale = get_object_or_404(Sale, pk=pk)
    if request.method == "POST":
        delete_sale(sale)
        messages.success(request, "Sale deleted and stock restored.")
        return redirect("sales:sale_list")
    return render(request, "confirm_delete.html", {"object": sale, "title": f"Delete Sale {sale.invoice_no}", "cancel_url": reverse_lazy("sales:sale_detail", args=[sale.pk]), "active_menu": "sales"})