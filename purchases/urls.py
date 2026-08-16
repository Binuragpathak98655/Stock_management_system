from django.urls import path

from . import views

app_name = "purchases"

urlpatterns = [
    path("", views.purchase_list, name="purchase_list"),
    path("add/", views.purchase_create, name="purchase_create"),
    path("<int:pk>/", views.purchase_detail, name="purchase_detail"),
    path("<int:pk>/edit/", views.purchase_create, name="purchase_edit"),
    path("<int:pk>/post/", views.purchase_post, name="purchase_post"),
    path("<int:pk>/cancel/", views.purchase_cancel, name="purchase_cancel"),
    path("<int:pk>/return/", views.purchase_return, name="purchase_return"),
    path("<int:pk>/print/", views.purchase_invoice, name="purchase_print"),
    path("<int:pk>/invoice/", views.purchase_invoice, name="purchase_invoice"),
    path("<int:pk>/pay/", views.purchase_pay, name="purchase_pay"),
    path("<int:pk>/delete/", views.purchase_delete, name="purchase_delete"),
]