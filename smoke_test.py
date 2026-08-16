"""Smoke test: login as each role and GET every page. Run: python smoke_test.py"""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django

django.setup()

from django.test import Client
from django.urls import resolve

URLS = [
    "/",
    "/products/",
    "/products/create/",
    "/products/categories/",
    "/products/categories/edit/",
    "/products/units/",
    "/products/units/edit/",
    "/products/brands/",
    "/products/brands/edit/",
    "/inventory/stock/",
    "/inventory/ledger/",
    "/inventory/product/1/",
"/inventory/adjustments/",
    "/inventory/adjustments/create/",
    "/inventory/warehouses/",
    "/inventory/warehouses/edit/",
    "/inventory/transfers/",
    "/inventory/transfers/create/",
    "/products/1/sales-history/",
    "/suppliers/",
    "/suppliers/add/",
    "/suppliers/2/",
    "/suppliers/2/edit/",
    "/suppliers/2/payment/",
"/customers/",
    "/customers/create/",
    "/customers/1/",
    "/customers/1/edit/",
    "/customers/1/ledger/",
    "/customers/1/payment/",
    "/purchases/",
    "/purchases/add/",
    "/purchases/1/",
    "/purchases/1/print/",
    "/purchases/1/invoice/",
    "/purchases/1/pay/",
    "/purchases/1/return/",
"/sales/",
    "/sales/create/",
    "/sales/1/",
    "/sales/1/post/",
    "/sales/1/cancel/",
    "/sales/1/invoice/",
    "/sales/1/print/",
    "/sales/1/pay/",
    "/sales/1/return/",
    "/payments/expenses/",
    "/payments/expenses/create/",
    "/reports/sales/",
    "/reports/sales/excel/",
    "/reports/monthly-sales/",
    "/reports/monthly-sales/excel/",
    "/reports/purchases/",
    "/reports/purchases/excel/",
    "/reports/stock/",
    "/reports/stock/excel/",
    "/reports/product-sales/",
    "/reports/product-sales/excel/",
    "/reports/profit/",
    "/reports/profit/excel/",
    "/reports/vat/",
    "/reports/vat/excel/",
    "/reports/suppliers/",
    "/reports/suppliers/excel/",
    "/reports/customers/",
    "/reports/customers/excel/",
    "/reports/valuation/",
    "/reports/valuation/excel/",
    "/accounts/profile/",
    "/accounts/users/",
    "/accounts/users/create/",
]

USERS = [("admin", "admin123"), ("manager", "manager123"), ("accountant", "accountant123"), ("staff", "staff123")]

failures = []
for username, password in USERS:
    c = Client()
    ok = c.login(username=username, password=password)
    print(f"=== {username} (login={'OK' if ok else 'FAILED'})")
    for url in URLS:
        resp = c.get(url, HTTP_HOST="127.0.0.1")
        if resp.status_code in (200, 302):
            continue
        failures.append(f"{username} {url} -> {resp.status_code}")
        print(f"  FAIL {url} -> {resp.status_code}")

print()
if failures:
    print(f"{len(failures)} FAILURES:")
    for f in failures:
        print(" ", f)
else:
    print("ALL PAGES OK for all roles")
