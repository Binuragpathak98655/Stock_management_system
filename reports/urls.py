from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("sales/", views.sales_report, name="sales_report"),
    path("sales/excel/", views.sales_report_excel, name="sales_report_excel"),
    path("monthly-sales/", views.monthly_sales, name="monthly_sales"),
    path("monthly-sales/excel/", views.monthly_sales_excel, name="monthly_sales_excel"),
    path("purchases/", views.purchase_report, name="purchase_report"),
    path("purchases/excel/", views.purchase_report_excel, name="purchase_report_excel"),
    path("stock/", views.stock_report, name="stock_report"),
    path("stock/excel/", views.stock_report_excel, name="stock_report_excel"),
    path("product-sales/", views.product_sales_report, name="product_sales"),
    path("product-sales/excel/", views.product_sales_excel, name="product_sales_excel"),
    path("profit/", views.profit_report, name="profit_report"),
    path("profit/excel/", views.profit_report_excel, name="profit_report_excel"),
    path("vat/", views.vat_report, name="vat_report"),
    path("vat/excel/", views.vat_report_excel, name="vat_report_excel"),
    path("suppliers/", views.supplier_report, name="supplier_report"),
    path("suppliers/excel/", views.supplier_report_excel, name="supplier_report_excel"),
    path("customers/", views.customer_report, name="customer_report"),
    path("customers/excel/", views.customer_report_excel, name="customer_report_excel"),
    path("valuation/", views.stock_valuation, name="stock_valuation"),
    path("valuation/excel/", views.stock_valuation_excel, name="stock_valuation_excel"),
]