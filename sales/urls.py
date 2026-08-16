from django.urls import path

from . import views

app_name = "sales"

urlpatterns = [
    path("", views.sale_list, name="sale_list"),
    path("create/", views.sale_create, name="sale_create"),
    path("<int:pk>/", views.sale_detail, name="sale_detail"),
    path("<int:pk>/post/", views.sale_post, name="sale_post"),
    path("<int:pk>/cancel/", views.sale_cancel, name="sale_cancel"),
    path("<int:pk>/invoice/", views.sale_invoice, name="sale_invoice"),
    path("<int:pk>/print/", views.sale_invoice, name="sale_print"),
    path("<int:pk>/pay/", views.sale_pay, name="sale_pay"),
    path("<int:pk>/return/", views.sale_return, name="sale_return"),
    path("<int:pk>/delete/", views.sale_delete, name="sale_delete"),
]