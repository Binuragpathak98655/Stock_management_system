from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.stock_list, name="inventory_root"),
    path("stock/", views.stock_list, name="stock_list"),
    path("ledger/", views.stock_ledger, name="stock_ledger"),
    path("product/<int:pk>/", views.product_stock_detail, name="product_stock_detail"),
    path("adjustments/", views.adjustment_list, name="adjustment_list"),
    path("adjustments/create/", views.adjustment_create, name="adjustment_create"),
    path("warehouses/", views.warehouse_list, name="warehouse_list"),
    path("warehouses/edit/", views.warehouse_edit, name="warehouse_edit"),
    path("transfers/", views.transfer_list, name="transfer_list"),
    path("transfers/create/", views.transfer_create, name="transfer_create"),
]