from decimal import Decimal
import json

from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction as db_transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from products.models import Product
from .forms import StockAdjustmentForm, StockTransferForm, WarehouseForm
from .models import StockAdjustment, StockTransaction, StockTransfer, StockTransferItem, Warehouse
from .services import create_stock_transaction


def _next_no(prefix):
    obj = StockAdjustment if prefix == "ADJ" else StockTransfer
    field = "adjustment_no" if prefix == "ADJ" else "transfer_no"
    last = obj.objects.order_by("-" + field).values_list(field, flat=True).first()
    if not last:
        return f"{prefix}-0001"
    try:
        return f"{prefix}-{int(last.split('-')[-1]) + 1:04d}"
    except ValueError:
        return f"{prefix}-0001"


@login_required
def stock_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    products = Product.objects.select_related("category", "brand", "unit")
    if q:
        products = products.filter(name__icontains=q) | products.filter(sku__icontains=q)

    rows = []
    for p in products:
        stock = p.current_stock
        rows.append(
            {
                "product": p,
                "stock": stock,
                "min_stock": p.min_stock,
                "status": "out" if stock <= 0 else ("low" if stock <= p.min_stock else "ok"),
            }
        )
    if status == "low":
        rows = [r for r in rows if r["status"] in ("low", "out")]
    elif status == "out":
        rows = [r for r in rows if r["status"] == "out"]

    rows.sort(key=lambda r: (r["status"] != "out", r["status"] != "low", r["product"].name))
    return render(request, "inventory/stock_list.html", {"rows": rows, "q": q, "status": status, "active_menu": "stock"})


@login_required
def stock_ledger(request):
    product_id = request.GET.get("product", "")
    qs = StockTransaction.objects.select_related("product", "created_by").filter(product__is_active=True)
    if product_id:
        qs = qs.filter(product_id=product_id)
    ledger = qs[:500]
    running = Decimal("0")
    rows = []
    for entry in reversed(list(ledger)):
        running += entry.signed_quantity
        rows.append({"entry": entry, "balance": running})
    rows.reverse()
    return render(
        request,
        "inventory/stock_ledger.html",
        {"rows": rows, "products": Product.objects.filter(is_active=True), "product_id": product_id, "active_menu": "ledger"},
    )


@role_required("ADMIN", "MANAGER")
def adjustment_create(request):
    if request.method == "POST":
        form = StockAdjustmentForm(request.POST)
        if form.is_valid():
            adjustment = form.save(commit=False)
            adjustment.adjustment_no = _next_no("ADJ")
            adjustment.created_by = request.user
            adjustment.save()
            create_stock_transaction(
                adjustment.product,
                adjustment.adjustment_type,
                adjustment.quantity,
                reference=adjustment,
                note=adjustment.reason,
                created_by=request.user,
            )
            messages.success(request, f"Adjustment {adjustment.adjustment_no} recorded.")
            return redirect("inventory:adjustment_list")
    else:
        form = StockAdjustmentForm()
    return render(request, "inventory/adjustment_form.html", {"form": form, "title": "Stock Adjustment", "active_menu": "adjustments"})


@login_required
def adjustment_list(request):
    adjustments = StockAdjustment.objects.select_related("product", "created_by")
    return render(request, "inventory/adjustment_list.html", {"adjustments": adjustments, "active_menu": "adjustments"})


@login_required
def warehouse_list(request):
    warehouses = Warehouse.objects.all()
    return render(request, "inventory/warehouse_list.html", {"warehouses": warehouses, "active_menu": "warehouses"})


@role_required("ADMIN", "MANAGER")
def warehouse_edit(request):
    pk = request.GET.get("pk")
    instance = get_object_or_404(Warehouse, pk=pk) if pk else None
    if request.method == "POST":
        form = WarehouseForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, "Warehouse saved.")
            return redirect("inventory:warehouse_list")
    else:
        form = WarehouseForm(instance=instance)
    return render(request, "inventory/warehouse_form.html", {"form": form, "title": "Warehouse", "active_menu": "warehouses"})


@role_required("ADMIN", "MANAGER")
def transfer_create(request):
    products_json = json.dumps(
        [
            {"id": p.pk, "name": p.name, "stock": float(p.current_stock)}
            for p in Product.objects.filter(is_active=True)
        ]
    )
    if request.method == "POST":
        form = StockTransferForm(request.POST)
        items_raw = request.POST.getlist("product_id[]")
        quantities = request.POST.getlist("quantity[]")
        items = [(pid, qty) for pid, qty in zip(items_raw, quantities) if pid and qty]
        if form.is_valid() and items:
            try:
                with db_transaction.atomic():
                    transfer = form.save(commit=False)
                    last = StockTransfer.objects.order_by("-transfer_no").first()
                    transfer.transfer_no = "TRF-0001" if not last else f"TRF-{int(last.transfer_no.split('-')[-1]) + 1:04d}"
                    transfer.created_by = request.user
                    transfer.save()
                    for pid, qty in items:
                        product = get_object_or_404(Product, pk=pid)
                        qty_dec = Decimal(qty)
                        if qty_dec <= 0:
                            continue
                        if qty_dec > product.current_stock:
                            raise ValueError(f"Insufficient stock for {product.name}: only {product.current_stock} available.")
                        StockTransferItem.objects.create(transfer=transfer, product=product, quantity=qty_dec)
                        # Neutral ledger entries for audit (transfer in/out cancel at product level)
                        create_stock_transaction(
                            product,
                            StockTransaction.TRANSFER_OUT,
                            qty_dec,
                            reference=transfer,
                            note=f"Transfer {transfer.transfer_no} out to {transfer.to_warehouse.name}",
                            created_by=request.user,
                        )
                        create_stock_transaction(
                            product,
                            StockTransaction.TRANSFER_IN,
                            qty_dec,
                            reference=transfer,
                            note=f"Transfer {transfer.transfer_no} in from {transfer.from_warehouse.name}",
                            created_by=request.user,
                        )
            except ValueError as exc:
                messages.error(request, str(exc))
                form = StockTransferForm(request.POST)
                return render(request, "inventory/transfer_form.html", {"form": form, "title": "New Stock Transfer", "active_menu": "transfers", "products_json": products_json})
            messages.success(request, f"Transfer {transfer.transfer_no} created.")
            return redirect("inventory:transfer_list")
        messages.error(request, "Please fix the errors and add at least one product.")
    else:
        form = StockTransferForm()
    return render(request, "inventory/transfer_form.html", {"form": form, "title": "New Stock Transfer", "active_menu": "transfers", "products_json": products_json})


@login_required
def transfer_list(request):
    transfers = StockTransfer.objects.select_related("from_warehouse", "to_warehouse", "created_by").prefetch_related("items__product")
    return render(request, "inventory/transfer_list.html", {"transfers": transfers, "active_menu": "transfers"})