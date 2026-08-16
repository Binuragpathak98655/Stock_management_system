from datetime import date, timedelta
from decimal import Decimal

from accounts.decorators import role_required
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render

from customers.models import Customer
from payments.models import Expense
from products.models import Product
from purchases.models import Purchase
from sales.models import Sale
from suppliers.models import Supplier

from .utils import export_excel


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


def _request_year(request):
    try:
        return int(request.GET.get("year", date.today().year))
    except (TypeError, ValueError):
        return date.today().year


def _date_range(request):
    start = request.GET.get("start") or (date.today() - timedelta(days=30)).isoformat()
    end = request.GET.get("end") or date.today().isoformat()
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError:
        start_date, end_date = date.today() - timedelta(days=30), date.today()
    if start_date > end_date:
        start_date, end_date = end_date, start_date
    return start_date, end_date


def _ctx(request, extra):
    start, end = _date_range(request)
    ctx = {"start": start.isoformat(), "end": end.isoformat(), "range_label": f"{start} → {end}"}
    ctx.update(extra)
    return ctx


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def sales_report(request):
    start, end = _date_range(request)
    sales = (
        _scoped(request, Sale.objects.filter(sale_date__range=(start, end)))
        .exclude(status=Sale.Status.DRAFT)
        .exclude(status=Sale.Status.CANCELLED)
        .select_related("customer")
        .prefetch_related("items")
    )
    total = sales.aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
    paid = sales.aggregate(t=Sum("paid_amount"))["t"] or Decimal("0")
    vat = sales.aggregate(t=Sum("tax"))["t"] or Decimal("0")
    count = sales.count()
    revenue = cost = Decimal("0")
    for s in sales:
        for item in s.items.all():
            revenue += item.taxable_amount
            cost += item.quantity * item.unit_cost
    profit = revenue - cost
    return render(
        request,
        "reports/sales_report.html",
        _ctx(request, {"sales": sales, "total": total, "paid": paid, "vat": vat, "count": count, "revenue": revenue, "cost": cost, "profit": profit, "active_menu": "rep_sales"}),
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def sales_report_excel(request):
    start, end = _date_range(request)
    sales = (
        _scoped(request, Sale.objects.filter(sale_date__range=(start, end)))
        .exclude(status=Sale.Status.DRAFT)
        .exclude(status=Sale.Status.CANCELLED)
        .select_related("customer")
    )
    rows = []
    for s in sales:
        cost = sum((i.quantity * i.unit_cost for i in s.items.all()), Decimal("0"))
        rows.append((s.invoice_no, s.customer.name, s.sale_date, s.subtotal, s.discount, s.taxable_amount, s.tax, s.grand_total, s.paid_amount, s.due_amount, cost, s.grand_total - cost, s.get_payment_status_display()))
    return export_excel(
        f"sales_report_{start}_{end}",
        "Sales Report",
        ["Invoice", "Customer", "Date", "Subtotal", "Discount", "Taxable", "VAT", "Grand Total", "Paid", "Due", "COGS", "Gross Profit", "Status"],
        rows,
    )


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def monthly_sales(request):
    year = _request_year(request)
    monthly = []
    for m in range(1, 13):
        s = _scoped(request, Sale.objects.filter(sale_date__year=year, sale_date__month=m)).exclude(status=Sale.Status.DRAFT).exclude(status=Sale.Status.CANCELLED)
        monthly.append({"month": f"{year}-{m:02d}", "count": s.count(), "total": s.aggregate(t=Sum("grand_total"))["t"] or 0})
    return render(request, "reports/monthly_sales.html", {"year": year, "monthly": monthly, "active_menu": "rep_monthly"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def monthly_sales_excel(request):
    year = _request_year(request)
    rows = []
    for m in range(1, 13):
        s = _scoped(request, Sale.objects.filter(sale_date__year=year, sale_date__month=m)).exclude(status=Sale.Status.DRAFT).exclude(status=Sale.Status.CANCELLED)
        rows.append((f"{year}-{m:02d}", s.count(), s.aggregate(t=Sum("grand_total"))["t"] or 0))
    return export_excel(f"monthly_sales_{year}", "Monthly Sales", ["Month", "Invoices", "Total"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_report(request):
    start, end = _date_range(request)
    purchases = (
        _scoped(request, Purchase.objects.filter(purchase_date__range=(start, end)))
        .exclude(status=Purchase.Status.DRAFT)
        .exclude(status=Purchase.Status.CANCELLED)
        .select_related("supplier")
    )
    total = purchases.aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
    paid = purchases.aggregate(t=Sum("paid_amount"))["t"] or Decimal("0")
    return render(request, "reports/purchase_report.html", _ctx(request, {"purchases": purchases, "total": total, "paid": paid, "count": purchases.count(), "active_menu": "rep_purchases"}))


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def purchase_report_excel(request):
    start, end = _date_range(request)
    purchases = (
        _scoped(request, Purchase.objects.filter(purchase_date__range=(start, end)))
        .exclude(status=Purchase.Status.DRAFT)
        .exclude(status=Purchase.Status.CANCELLED)
        .select_related("supplier")
    )
    rows = [(p.invoice_no, p.supplier.name, p.purchase_date, p.subtotal, p.discount, p.tax, p.grand_total, p.paid_amount, p.due_amount, p.get_payment_status_display()) for p in purchases]
    return export_excel(f"purchase_report_{start}_{end}", "Purchase Report", ["Invoice", "Supplier", "Date", "Subtotal", "Discount", "VAT", "Grand Total", "Paid", "Due", "Status"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def stock_report(request):
    products = _scoped(request, Product.objects.select_related("category", "brand", "unit").filter(is_active=True))
    rows = []
    for p in products:
        stock = p.current_stock
        rows.append({"product": p, "stock": stock, "value": stock * p.purchase_price, "min": p.min_stock, "status": "out" if stock <= 0 else ("low" if stock <= p.min_stock else "ok")})
    total_value = sum(r["value"] for r in rows)
    return render(request, "reports/stock_report.html", {"rows": rows, "total_value": total_value, "active_menu": "rep_stock"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def stock_report_excel(request):
    products = _scoped(request, Product.objects.select_related("category", "brand", "unit").filter(is_active=True))
    rows = []
    for p in products:
        stock = p.current_stock
        rows.append((p.name, p.sku, p.category.name, p.unit.short_name or p.unit.name, stock, p.min_stock, p.purchase_price, stock * p.purchase_price))
    return export_excel("stock_report", "Stock Report", ["Product", "SKU", "Category", "Unit", "Stock", "Min Stock", "Cost", "Value"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def product_sales_report(request):
    start, end = _date_range(request)
    product_id = request.GET.get("product", "")
    base_sales = _scoped(request, Sale.objects.filter(sale_date__range=(start, end))).exclude(status=Sale.Status.DRAFT).exclude(status=Sale.Status.CANCELLED)
    items = base_sales.values("items__product").exclude(items__product=None)
    if product_id:
        items = items.filter(items__product_id=product_id)
    aggregated = (
        items.annotate(qty=Sum("items__quantity"), revenue=Sum("items__line_total"))
        .order_by("-qty")
    )
    rows = []
    for row in aggregated:
        product = _scoped(request, Product.objects.filter(pk=row["items__product"])).first()
        if not product:
            continue
        rows.append({"product": product, "qty": row["qty"], "revenue": row["revenue"]})
    return render(request, "reports/product_sales.html", _ctx(request, {"rows": rows, "products": _scoped(request, Product.objects.filter(is_active=True)), "product_id": product_id, "active_menu": "rep_product"}))


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def product_sales_excel(request):
    start, end = _date_range(request)
    base_sales = _scoped(request, Sale.objects.filter(sale_date__range=(start, end))).exclude(status=Sale.Status.DRAFT).exclude(status=Sale.Status.CANCELLED)
    items = base_sales.values("items__product").exclude(items__product=None)
    aggregated = items.annotate(qty=Sum("items__quantity"), revenue=Sum("items__line_total")).order_by("-qty")
    rows = []
    for row in aggregated:
        product = _scoped(request, Product.objects.filter(pk=row["items__product"])).first()
        if product:
            rows.append((product.name, product.sku, row["qty"], row["revenue"]))
    return export_excel(f"product_sales_{start}_{end}", "Product-wise Sales", ["Product", "SKU", "Quantity", "Revenue"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def profit_report(request):
    start, end = _date_range(request)
    rows = []
    sales = (
        _scoped(request, Sale.objects.filter(sale_date__range=(start, end)))
        .exclude(status=Sale.Status.DRAFT)
        .exclude(status=Sale.Status.CANCELLED)
        .prefetch_related("items__product")
    )
    for sale in sales:
        for item in sale.items.all():
            rows.append({"sale": sale, "item": item})
    revenue = sum((r["item"].taxable_amount for r in rows), Decimal("0"))
    cost = sum((r["item"].quantity * r["item"].unit_cost for r in rows), Decimal("0"))
    profit = revenue - cost
    expenses = _scoped(request, Expense.objects.filter(expense_date__range=(start, end))).aggregate(t=Sum("amount"))["t"] or Decimal("0")
    net_profit = profit - expenses
    return render(request, "reports/profit_report.html", _ctx(request, {"rows": rows, "revenue": revenue, "cost": cost, "profit": profit, "expenses": expenses, "net_profit": net_profit, "active_menu": "rep_profit"}))


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def profit_report_excel(request):
    start, end = _date_range(request)
    rows = []
    revenue = cost = Decimal("0")
    sales = (
        _scoped(request, Sale.objects.filter(sale_date__range=(start, end)))
        .exclude(status=Sale.Status.DRAFT)
        .exclude(status=Sale.Status.CANCELLED)
        .prefetch_related("items__product")
    )
    for sale in sales:
        for item in sale.items.all():
            profit = item.taxable_amount - item.quantity * item.unit_cost
            revenue += item.taxable_amount
            cost += item.quantity * item.unit_cost
            rows.append((sale.invoice_no, sale.sale_date, item.product.name, item.quantity, item.unit_price, item.unit_cost, item.line_total, profit))
    expenses = _scoped(request, Expense.objects.filter(expense_date__range=(start, end)))
    for e in expenses:
        rows.append(("EXPENSE", e.expense_date, e.title, "", "", "", e.amount, -e.amount))
    return export_excel(f"profit_report_{start}_{end}", "Profit Report", ["Invoice", "Date", "Item", "Qty", "Price", "Cost", "Line Total", "Profit"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def vat_report(request):
    start, end = _date_range(request)
    sales = _scoped(request, Sale.objects.filter(sale_date__range=(start, end))).exclude(status=Sale.Status.DRAFT).exclude(status=Sale.Status.CANCELLED)
    purchases = _scoped(request, Purchase.objects.filter(purchase_date__range=(start, end))).exclude(status=Purchase.Status.DRAFT).exclude(status=Purchase.Status.CANCELLED)
    sales_vat = sales.aggregate(t=Sum("tax"))["t"] or Decimal("0")
    purchase_vat = purchases.aggregate(t=Sum("tax"))["t"] or Decimal("0")
    net = sales_vat - purchase_vat
    return render(request, "reports/vat_report.html", _ctx(request, {"sales": sales, "purchases": purchases, "sales_vat": sales_vat, "purchase_vat": purchase_vat, "net": net, "active_menu": "rep_vat"}))


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def vat_report_excel(request):
    start, end = _date_range(request)
    rows = []
    for s in _scoped(request, Sale.objects.filter(sale_date__range=(start, end))).exclude(status=Sale.Status.DRAFT).exclude(status=Sale.Status.CANCELLED):
        rows.append(("SALE", s.invoice_no, s.sale_date, s.grand_total, s.tax))
    for p in _scoped(request, Purchase.objects.filter(purchase_date__range=(start, end))).exclude(status=Purchase.Status.DRAFT).exclude(status=Purchase.Status.CANCELLED):
        rows.append(("PURCHASE", p.invoice_no, p.purchase_date, p.grand_total, p.tax))
    return export_excel(f"vat_report_{start}_{end}", "VAT Report", ["Type", "Invoice", "Date", "Amount", "VAT"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def supplier_report(request):
    suppliers = _scoped(request, Supplier.objects.all())
    return render(request, "reports/supplier_report.html", {"suppliers": suppliers, "active_menu": "rep_suppliers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def supplier_report_excel(request):
    rows = []
    for s in _scoped(request, Supplier.objects.all()):
        rows.append((s.name, s.contact_person, s.phone, s.total_purchases, s.total_paid, s.total_returns, s.outstanding_balance))
    return export_excel("supplier_report", "Supplier Report", ["Supplier", "Contact", "Phone", "Purchases", "Paid", "Returns", "Outstanding"], rows)


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def customer_report(request):
    customers = _scoped(request, Customer.objects.all())
    return render(request, "reports/customer_report.html", {"customers": customers, "active_menu": "rep_customers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def customer_report_excel(request):
    rows = []
    for c in _scoped(request, Customer.objects.all()):
        rows.append((c.name, c.contact_person, c.phone, c.total_sales, c.total_received, c.total_returns, c.receivables))
    return export_excel("customer_report", "Customer Report", ["Customer", "Contact", "Phone", "Sales", "Received", "Returns", "Receivable"], rows)


@login_required
def stock_valuation(request):
    products = _scoped(request, Product.objects.filter(is_active=True))
    rows = []
    for p in products:
        stock = p.current_stock
        rows.append({"product": p, "stock": stock, "cost_price": p.purchase_price, "value": stock * p.purchase_price})
    total = sum((r["value"] for r in rows), Decimal("0"))
    return render(request, "reports/stock_valuation.html", {"rows": rows, "total": total, "active_menu": "rep_valuation"})


@login_required
def stock_valuation_excel(request):
    products = _scoped(request, Product.objects.filter(is_active=True))
    rows = []
    for p in products:
        stock = p.current_stock
        rows.append((p.name, p.sku, stock, p.purchase_price, stock * p.purchase_price))
    return export_excel("stock_valuation", "Stock Valuation", ["Product", "SKU", "Stock", "Cost Price", "Value"], rows)