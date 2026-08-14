from django.db.models import Sum

from customers.models import Customer
from products.models import Product
from purchases.models import Purchase
from sales.models import Sale
from suppliers.models import Supplier
from .models import StockTransaction


def low_stock_count():
    return sum(1 for p in Product.objects.filter(is_active=True) if p.is_low_stock)


def out_of_stock_count():
    return sum(1 for p in Product.objects.filter(is_active=True) if p.is_out_of_stock)


def global_sidebar(request):
    if not request.user.is_authenticated:
        return {}
    return {
        "sidebar_low_stock_count": low_stock_count(),
        "sidebar_product_count": Product.objects.filter(is_active=True).count(),
    }