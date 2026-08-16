from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from inventory.models import StockTransaction
from .forms import BrandForm, CategoryForm, ProductForm, UnitForm
from .models import Brand, Category, Product, Unit


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


@login_required
def product_list(request):
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    status = request.GET.get("status", "")

    products = _scoped(request, Product.objects.select_related("category", "brand", "unit"))
    if q:
        products = products.filter(name__icontains=q) | products.filter(sku__icontains=q)
    if category:
        products = products.filter(category_id=category)
    if status == "low":
        products = [p for p in products if p.is_low_stock]
    elif status == "out":
        products = [p for p in products if p.is_out_of_stock]

    return render(
        request,
        "products/product_list.html",
        {
            "products": products,
            "categories": _scoped(request, Category.objects.all()),
            "q": q,
            "category": category,
            "status": status,
            "active_menu": "products",
        },
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def product_create(request):
    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            if request.active_company:
                form.instance.company = request.active_company
            product = form.save()
            if product.opening_stock > 0:
                opening_stock = StockTransaction(
                    product=product,
                    transaction_type=StockTransaction.OPENING,
                    quantity=product.opening_stock,
                    unit_cost=product.purchase_price,
                    note="Opening stock",
                    created_by=request.user,
                )
                if request.active_company:
                    opening_stock.company = request.active_company
                opening_stock.save()
            messages.success(request, f"Product '{product.name}' created.")
            return redirect("products:product_list")
    else:
        form = ProductForm()
    return render(request, "products/product_form.html", {"form": form, "title": "Add Product", "active_menu": "products"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def product_edit(request, pk):
    product = get_object_or_404(_scoped(request, Product.objects), pk=pk)
    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            form.save()
            messages.success(request, "Product updated.")
            return redirect("products:product_list")
    else:
        form = ProductForm(instance=product)
    return render(request, "products/product_form.html", {"form": form, "product": product, "title": f"Edit Product: {product.name}", "active_menu": "products"})


@role_required("ADMIN", "MANAGER")
def product_delete(request, pk):
    product = get_object_or_404(_scoped(request, Product.objects), pk=pk)
    if request.method == "POST":
        has_history = (
            product.stock_transactions.exists()
            or product.purchase_items.exists()
            or product.sale_items.exists()
            or product.purchase_returns.exists()
            or product.sale_return_items.exists()
            or product.adjustments.exists()
            or product.transfer_items.exists()
        )
        if has_history:
            product.is_active = False
            product.save(update_fields=["is_active", "updated_at"])
            messages.warning(request, f"'{product.name}' has transaction history and was deactivated instead of deleted (history must be preserved).")
        else:
            product.delete()
            messages.success(request, "Product deleted.")
        return redirect("products:product_list")
    return render(request, "confirm_delete.html", {"object": product, "title": "Delete Product", "cancel_url": reverse_lazy("products:product_list"), "active_menu": "products"})


@login_required
def product_sales_history(request, pk):
    from decimal import Decimal

    from sales.models import Sale

    product = get_object_or_404(_scoped(request, Product.objects), pk=pk)
    items = product.sale_items.select_related("sale__customer").order_by("-sale__sale_date", "-sale__id") # type: ignore
    total_qty = sum((i.quantity for i in items), Decimal("0"))
    revenue = sum((i.taxable_amount for i in items), Decimal("0"))
    profit = sum((i.profit for i in items), Decimal("0"))
    return render(
        request,
        "products/product_sales_history.html",
        {"product": product, "items": items, "total_qty": total_qty, "revenue": revenue, "profit": profit, "active_menu": "products"},
    )


def _generic_list(request, model, template, title, url_name, create_perms=("ADMIN", "MANAGER")):
    items = _scoped(request, model.objects.all())
    q = request.GET.get("q", "").strip()
    if q:
        items = items.filter(name__icontains=q)
    return render(request, template, {"items": items, "title": title, "q": q, "active_menu": url_name})


def _generic_edit(request, model, form_class, template, title, url_name, perms=("ADMIN", "MANAGER")):
    pk = request.POST.get("pk") or request.GET.get("pk")
    instance = get_object_or_404(_scoped(request, model.objects), pk=pk) if pk else None
    if request.method == "POST":
        form = form_class(request.POST, instance=instance)
        if form.is_valid():
            if request.active_company and instance is None:
                form.instance.company = request.active_company
            form.save()
            messages.success(request, "Saved.")
            return redirect(url_name)
    else:
        form = form_class(instance=instance)
    return render(request, template, {"form": form, "title": title, "active_menu": url_name})


@role_required("ADMIN", "MANAGER")
def category_list(request):
    return _generic_list(request, Category, "products/category_list.html", "Categories", "categories")


@role_required("ADMIN", "MANAGER")
def category_edit(request):
    return _generic_edit(request, Category, CategoryForm, "products/category_form.html", "Category", "products:category_list")


@role_required("ADMIN", "MANAGER")
def unit_list(request):
    return _generic_list(request, Unit, "products/unit_list.html", "Units", "units")


@role_required("ADMIN", "MANAGER")
def unit_edit(request):
    return _generic_edit(request, Unit, UnitForm, "products/unit_form.html", "Unit", "products:unit_list")


@role_required("ADMIN", "MANAGER")
def brand_list(request):
    return _generic_list(request, Brand, "products/brand_list.html", "Brands", "brands")


@role_required("ADMIN", "MANAGER")
def brand_edit(request):
    return _generic_edit(request, Brand, BrandForm, "products/brand_form.html", "Brand", "products:brand_list")


@role_required("ADMIN", "MANAGER")
def master_delete(request, model, pk, redirect_url):
    obj = get_object_or_404(_scoped(request, model.objects), pk=pk)
    if request.method == "POST":
        obj.delete()
        messages.success(request, "Deleted.")
        return redirect(redirect_url)
    return render(request, "confirm_delete.html", {"object": obj, "title": "Delete", "cancel_url": redirect_url, "active_menu": ""})


@role_required("ADMIN", "MANAGER")
def category_delete(request, pk):
    return master_delete(request, Category, pk, "products:category_list")


@role_required("ADMIN", "MANAGER")
def unit_delete(request, pk):
    return master_delete(request, Unit, pk, "products:unit_list")


@role_required("ADMIN", "MANAGER")
def brand_delete(request, pk):
    return master_delete(request, Brand, pk, "products:brand_list")