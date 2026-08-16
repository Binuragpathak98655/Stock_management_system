"""Seed demo data: users, units, categories, brands, products, supplier, customer,
one purchase and one sale with full stock ledger entries.

Usage: python manage.py seed
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from customers.models import Customer
from inventory.models import StockTransaction, Warehouse
from products.models import Brand, Category, Product, Unit
from purchases.models import Purchase
from purchases.services import create_purchase, post_purchase
from sales.models import Sale
from sales.services import create_sale, post_sale
from suppliers.models import Supplier


class Command(BaseCommand):
    help = "Seed demo data for development"

    def handle(self, *args, **options):
        User = get_user_model()

        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", "admin123", role="ADMIN")
            self.stdout.write("-> created superuser admin/admin123")
        else:
            self.stdout.write("-> admin exists, skipped")

        for username, password, role, first in [
            ("manager", "manager123", "MANAGER", "Manager"),
            ("accountant", "accountant123", "ACCOUNTANT", "Accountant"),
            ("staff", "staff123", "STAFF", "Staff"),
        ]:
            if not User.objects.filter(username=username).exists():
                User.objects.create_user(username, password=password, role=role, first_name=first)
                self.stdout.write(f"-> created {username}/{password} ({role})")

        units = [("Kilogram", "kg"), ("Piece", "pcs"), ("Liter", "L"), ("Box", "box"), ("Meter", "m")]
        for name, short in units:
            Unit.objects.get_or_create(name=name, defaults={"short_name": short})
        self.stdout.write("-> units done")

        categories = ["Electronics", "Groceries", "Stationary", "Clothing", "Pharmacy"]
        category_objs = {}
        for name in categories:
            category_objs[name], _ = Category.objects.get_or_create(name=name)
        self.stdout.write("-> categories done")

        brands = ["Samsung", "Unilever", "ACME", "Local"]
        for name in brands:
            Brand.objects.get_or_create(name=name)
        self.stdout.write("-> brands done")

        product_data = [
            ("Laptop Charger", "ELC-001", "Electronics", "Samsung", "Piece", 1200, 1500, 10, 25),
            ("Wireless Mouse", "ELC-002", "Electronics", "Samsung", "Piece", 550, 750, 15, 40),
            ("Rice 5kg", "GRC-001", "Groceries", "Local", "Kilogram", 320, 380, 30, 100),
            ("Cooking Oil 2L", "GRC-002", "Groceries", "Unilever", "Liter", 380, 420, 20, 60),
            ("Copy Book", "STA-001", "Stationary", "ACME", "Piece", 35, 50, 50, 200),
            ("Ball Pen", "STA-002", "Stationary", "ACME", "Box", 120, 180, 25, 80),
            ("T-Shirt XL", "CLT-001", "Clothing", "Local", "Piece", 350, 550, 12, 30),
            ("Paracetamol", "PHA-001", "Pharmacy", "Local", "Box", 90, 150, 8, 20),
        ]
        for name, sku, cat, brand, unit, pp, sp, min_stock, opening in product_data:
            if Product.objects.filter(sku=sku).exists():
                continue
            product = Product.objects.create(
                name=name,
                sku=sku,
                category=category_objs[cat],
                brand=Brand.objects.get(name=brand),
                unit=Unit.objects.get(name=unit),
                purchase_price=Decimal(pp),
                selling_price=Decimal(sp),
                min_stock=Decimal(min_stock),
                opening_stock=Decimal(opening),
            )
            if opening > 0:
                StockTransaction.objects.create(
                    product=product,
                    transaction_type=StockTransaction.OPENING,
                    quantity=Decimal(opening),
                    unit_cost=Decimal(pp),
                    note="Opening stock (seed)",
                )
        self.stdout.write(f"-> {Product.objects.count()} products")

        if Warehouse.objects.count() == 0:
            Warehouse.objects.create(name="Main Warehouse", address="Unit 1, Main Road")
            Warehouse.objects.create(name="Showroom", address="Shop 4, Market Complex")
            self.stdout.write("-> warehouses done")

        if not Supplier.objects.exists():
            Supplier.objects.create(name="TechMart Ltd.", company="TechMart", contact_person="Rahim", phone="01700000001", email="sales@techmart.example", address="Dhaka")
            Supplier.objects.create(name="Fresh Foods", company="Fresh Foods Co.", contact_person="Karim", phone="01700000002", email="info@freshfoods.example")
            self.stdout.write("-> suppliers done")

        if not Customer.objects.exists():
            Customer.objects.create(name="Walk-in Customer", contact_person="", phone="00000000000", address="")
            Customer.objects.create(name="Rashed Traders", company="Rashed Traders", contact_person="Rashed", phone="01711111111", email="rash@example.com", address="Chittagong")
            self.stdout.write("-> customers done")

        supplier = Supplier.objects.first()
        customer = Customer.objects.first()

        laptop_charger = Product.objects.get(sku="ELC-001")
        mouse = Product.objects.get(sku="ELC-002")
        rice = Product.objects.get(sku="GRC-001")

        if not Purchase.objects.exists():
            purchase = create_purchase(
                None,
                supplier,
                date.today(),
                [
                    {"product": laptop_charger, "quantity": Decimal("20"), "unit_price": Decimal("1100")},
                    {"product": mouse, "quantity": Decimal("30"), "unit_price": Decimal("520")},
                    {"product": rice, "quantity": Decimal("100"), "unit_price": Decimal("310")},
                ],
                discount=100,
                tax_rate=Decimal("5"),
                paid_amount=10000,
                note="Demo data",
            )
            post_purchase(purchase)
            self.stdout.write("-> demo purchase posted")

        if not Sale.objects.exists():
            sale = create_sale(
                None,
                customer,
                date.today(),
                [
                    {"product": laptop_charger, "quantity": Decimal("5"), "unit_price": Decimal("1450")},
                    {"product": mouse, "quantity": Decimal("10"), "unit_price": Decimal("720")},
                    {"product": rice, "quantity": Decimal("20"), "unit_price": Decimal("370")},
                ],
                sale_type=Sale.SaleType.CREDIT,
                discount=0,
                tax_rate=Decimal("5"),
                paid_amount=8000,
                note="Demo data",
            )
            post_sale(sale)
            self.stdout.write("-> demo sale posted")

        self.stdout.write(self.style.SUCCESS("Seed complete."))
        self.stdout.write("Login: admin/admin123")