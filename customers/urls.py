from django.urls import path

from . import views

app_name = "customers"

urlpatterns = [
    path("", views.customer_list, name="customer_list"),
    path("create/", views.customer_create, name="customer_create"),
    path("<int:pk>/", views.customer_detail, name="customer_detail"),
    path("<int:pk>/edit/", views.customer_edit, name="customer_edit"),
    path("<int:pk>/delete/", views.customer_delete, name="customer_delete"),
    path("<int:pk>/activate/", views.customer_activate, name="customer_activate"),
    path("<int:pk>/ledger/", views.customer_ledger, name="customer_ledger"),
    path("<int:pk>/payment/", views.customer_payment_create, name="customer_payment"),
]