from django.urls import path

from . import views

app_name = "purchases"

urlpatterns = [
    path("", views.purchase_list, name="purchase_list"),
    path("create/", views.purchase_create, name="purchase_create"),
    path("<int:pk>/", views.purchase_detail, name="purchase_detail"),
    path("<int:pk>/invoice/", views.purchase_invoice, name="purchase_invoice"),
    path("<int:pk>/pay/", views.purchase_pay, name="purchase_pay"),
    path("<int:pk>/return/", views.purchase_return, name="purchase_return"),
    path("<int:pk>/delete/", views.purchase_delete, name="purchase_delete"),
]