from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from customers.models import Customer
from inventory.models import StockTransaction
from payments.models import Expense
from products.models import Product
from purchases.models import Purchase
from sales.models import Sale
from suppliers.models import Supplier


@login_required
def dashboard(request):
    today = timezone.localdate()

    total_products = Product.objects.filter(is_active=True).count()
    total_suppliers = Supplier.objects.filter(is_active=True).count()
    total_customers = Customer.objects.filter(is_active=True).count()

    today_sales = Sale.objects.filter(sale_date=today)
    today_purchases = Purchase.objects.filter(purchase_date=today)

    today_sales_total = today_sales.aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
    today_purchase_total = today_purchases.aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
    today_sales_count = today_sales.count()
    today_purchase_count = today_purchases.count()

    total_sales = Sale.objects.aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
    total_sales_received = Sale.objects.aggregate(t=Sum("paid_amount"))["t"] or Decimal("0")
    total_purchases = Purchase.objects.aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
    total_purchase_paid = Purchase.objects.aggregate(t=Sum("paid_amount"))["t"] or Decimal("0")
    total_expenses = Expense.objects.aggregate(t=Sum("amount"))["t"] or Decimal("0")

    receivables = sum((c.receivables for c in Customer.objects.all()), Decimal("0"))
    payables = sum((s.outstanding_balance for s in Supplier.objects.all()), Decimal("0"))

    low_stock = []
    out_of_stock = []
    stock_value = Decimal("0")
    for p in Product.objects.select_related("category").filter(is_active=True):
        stock = p.current_stock
        stock_value += stock * p.purchase_price
        if stock <= 0:
            out_of_stock.append((p, stock))
        elif stock <= p.min_stock:
            low_stock.append((p, stock))

    recent_sales = Sale.objects.select_related("customer").order_by("-id")[:8]
    recent_purchases = Purchase.objects.select_related("supplier").order_by("-id")[:8]

    last_7_days = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        total = Sale.objects.filter(sale_date=d).aggregate(t=Sum("grand_total"))["t"] or Decimal("0")
        last_7_days.append({"day": d.strftime("%a %d"), "total": float(total)})

    return render(
        request,
        "dashboard/dashboard.html",
        {
            "today": today,
            "total_products": total_products,
            "total_suppliers": total_suppliers,
            "total_customers": total_customers,
            "today_sales_total": today_sales_total,
            "today_purchase_total": today_purchase_total,
            "today_sales_count": today_sales_count,
            "today_purchase_count": today_purchase_count,
            "total_sales": total_sales,
            "total_sales_received": total_sales_received,
            "total_purchases": total_purchases,
            "total_purchase_paid": total_purchase_paid,
            "total_expenses": total_expenses,
            "receivables": receivables,
            "payables": payables,
            "low_stock": low_stock,
            "out_of_stock": out_of_stock,
            "stock_value": stock_value,
            "recent_sales": recent_sales,
            "recent_purchases": recent_purchases,
            "last_7_days": last_7_days,
            "chart_labels": [d["day"] for d in last_7_days],
            "chart_values": [d["total"] for d in last_7_days],
            "active_menu": "dashboard",
        },
    )