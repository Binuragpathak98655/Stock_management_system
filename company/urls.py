from django.urls import path

from . import views

app_name = "company"

urlpatterns = [
    path("select/", views.company_select, name="select"),
    path("open/<int:pk>/", views.company_open, name="open"),
    path("", views.company_list, name="company_list"),
    path("add/", views.company_create, name="company_create"),
    path("<int:pk>/edit/", views.company_edit, name="company_edit"),
    path("financial-years/", views.financial_year_list, name="financial_year_list"),
    path("financial-years/add/", views.financial_year_create, name="financial_year_create"),
    path("financial-years/<int:pk>/edit/", views.financial_year_edit, name="financial_year_edit"),
    path("financial-years/<int:pk>/close/", views.financial_year_close, name="financial_year_close"),
    path("switch-company/", views.switch_company, name="switch_company"),
    path("switch-financial-year/", views.switch_financial_year, name="switch_financial_year"),
    path("close/", views.close_company, name="close_company"),
    path("<int:pk>/members/", views.company_members, name="company_members"),
]