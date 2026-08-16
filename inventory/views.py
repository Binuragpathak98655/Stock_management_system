from decimal import Decimal

from accounts.decorators import role_required
from billing.services import apply_bs_date_fallback
from company.services import validate_transaction_date_for_request
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction as db_transaction
from django.db.models import Case, DecimalField, F, Sum, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from products.models import Product
from .forms import StockAdjustmentForm, StockTransferForm, WarehouseForm
from .models import StockAdjustment, StockTransaction, StockTransfer, StockTransferItem, Warehouse
from .services import create_stock_transaction, get_current_stock, get_stock_ledger, get_stock_value


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


def _next_no(prefix, company):
    from billing.models import DocumentSequence
    from billing.services import next_document_number

    if prefix == "ADJ":
        return next_document_number(
            company,
            DocumentSequence.STOCK_ADJUSTMENT,
            prefix="ADJ-",
            seed_model=StockAdjustment,
            seed_field="adjustment_no",
        )
    return next_document_number(
        company,
        DocumentSequence.STOCK_TRANSFER,
        prefix="TRF-",
        seed_model=StockTransfer,
        seed_field="transfer_no",
    )


@login_required
def stock_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    products = _scoped(request, Product.objects.select_related("category", "brand", "unit"))
    if q:
        products = products.filter(name__icontains=q) | products.filter(sku__icontains=q)

    rows = []
    for p in products:
        stock = p.current_stock
        rows.append(
            {
                "product": p,
                "stock": stock,
                "stock_value": stock * p.purchase_price,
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
    from django.core.paginator import Paginator

    product_id = request.GET.get("product", "")
    qs = _scoped(request, StockTransaction.objects.select_related("product", "created_by").filter(product__is_active=True))
    if product_id:
        qs = qs.filter(product_id=product_id)
    qs = qs.order_by("transaction_date", "id")
    paginator = Paginator(qs, 100)
    page = paginator.get_page(request.GET.get("page"))
    # Running balance must start from the cumulative stock BEFORE this page,
    # otherwise an older product's ledger would restart at zero mid-history.
    prior = qs[: paginator.per_page * (page.number - 1)].aggregate(
        t=Sum(
            Case(
                When(transaction_type__in=StockTransaction.POSITIVE_TYPES, then="quantity"),
                When(transaction_type__in=StockTransaction.NEGATIVE_TYPES, then=-F("quantity")),
                default=0,
                output_field=DecimalField(max_digits=14, decimal_places=3),
            )
        )
    )["t"] or Decimal("0")
    running = prior
    rows = []
    for entry in page.object_list:
        running += entry.signed_quantity
        rows.append({"entry": entry, "balance": running})
    return render(
        request,
        "inventory/stock_ledger.html",
        {"rows": rows, "page": page, "products": _scoped(request, Product.objects.filter(is_active=True)), "product_id": product_id, "active_menu": "ledger"},
    )


@login_required
def product_stock_detail(request, pk):
    product = get_object_or_404(_scoped(request, Product.objects.select_related("category", "unit", "brand")), pk=pk)
    ledger = get_stock_ledger(product)
    for row in ledger:
        entry = row["entry"]
        row["total_cost"] = entry.signed_quantity * entry.unit_cost
    return render(
        request,
        "inventory/product_stock_detail.html",
        {
            "product": product,
            "current_stock": get_current_stock(product),
            "stock_value": get_stock_value(product),
            "ledger": ledger,
            "active_menu": "ledger",
        },
    )


@role_required("ADMIN", "MANAGER")
def adjustment_create(request):
    if request.method == "POST":
        request.POST = apply_bs_date_fallback(request.POST, "transaction_date", "transaction_date_bs")
        form = StockAdjustmentForm(request.POST)
        if form.is_valid():
            try:
                validate_transaction_date_for_request(request, form.cleaned_data["transaction_date"])
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, "inventory/adjustment_form.html", {"form": form, "title": "Stock Adjustment", "active_menu": "adjustments"})
            adjustment = form.save(commit=False)
            if request.active_company:
                adjustment.company = request.active_company
            adjustment.adjustment_no = _next_no("ADJ", request.active_company)
            adjustment.created_by = request.user
            adjustment.save()
            create_stock_transaction(
                adjustment.product,
                adjustment.adjustment_type,
                adjustment.quantity,
                reference=adjustment,
                note=adjustment.reason,
                created_by=request.user,
                transaction_date=adjustment.transaction_date,
            )
            messages.success(request, f"Adjustment {adjustment.adjustment_no} recorded.")
            return redirect("inventory:adjustment_list")
    else:
        form = StockAdjustmentForm()
    return render(request, "inventory/adjustment_form.html", {"form": form, "title": "Stock Adjustment", "active_menu": "adjustments"})


@login_required
def adjustment_list(request):
    adjustments = _scoped(request, StockAdjustment.objects.select_related("product", "created_by"))
    return render(request, "inventory/adjustment_list.html", {"adjustments": adjustments, "active_menu": "adjustments"})


@login_required
def warehouse_list(request):
    warehouses = _scoped(request, Warehouse.objects.all())
    return render(request, "inventory/warehouse_list.html", {"warehouses": warehouses, "active_menu": "warehouses"})


@role_required("ADMIN", "MANAGER")
def warehouse_edit(request):
    pk = request.GET.get("pk")
    instance = get_object_or_404(_scoped(request, Warehouse.objects.all()), pk=pk) if pk else None
    if request.method == "POST":
        form = WarehouseForm(request.POST, instance=instance)
        if form.is_valid():
            warehouse = form.save(commit=False)
            if request.active_company:
                warehouse.company = request.active_company
            warehouse.save()
            messages.success(request, "Warehouse saved.")
            return redirect("inventory:warehouse_list")
    else:
        form = WarehouseForm(instance=instance)
    return render(request, "inventory/warehouse_form.html", {"form": form, "title": "Warehouse", "active_menu": "warehouses"})


@role_required("ADMIN", "MANAGER")
def transfer_create(request):
    products_json = [
        {"id": p.pk, "name": p.name, "stock": float(p.current_stock)}
        for p in _scoped(request, Product.objects.filter(is_active=True))
    ]
    if request.method == "POST":
        request.POST = apply_bs_date_fallback(request.POST, "transfer_date", "transfer_date_bs")
        form = StockTransferForm(request.POST)
        items_raw = request.POST.getlist("product_id[]")
        quantities = request.POST.getlist("quantity[]")
        items = [(pid, qty) for pid, qty in zip(items_raw, quantities) if pid and qty]
        if form.is_valid() and items:
            try:
                validate_transaction_date_for_request(request, form.cleaned_data["transfer_date"])
                with db_transaction.atomic():
                    transfer = form.save(commit=False)
                    if request.active_company:
                        transfer.company = request.active_company
                    transfer.transfer_no = _next_no("TRF", request.active_company)
                    transfer.created_by = request.user
                    transfer.save()
                    for pid, qty in items:
                        product = get_object_or_404(_scoped(request, Product.objects.all()), pk=pid)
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
                            transaction_date=transfer.transfer_date,
                        )
                        create_stock_transaction(
                            product,
                            StockTransaction.TRANSFER_IN,
                            qty_dec,
                            reference=transfer,
                            note=f"Transfer {transfer.transfer_no} in from {transfer.from_warehouse.name}",
                            created_by=request.user,
                            transaction_date=transfer.transfer_date,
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
    transfers = _scoped(request, StockTransfer.objects.select_related("from_warehouse", "to_warehouse", "created_by").prefetch_related("items__product"))
    return render(request, "inventory/transfer_list.html", {"transfers": transfers, "active_menu": "transfers"})