from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("convert-date/", views.convert_date, name="convert_date"),
]