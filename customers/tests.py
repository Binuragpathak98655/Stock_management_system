from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase

from customers.models import Customer
from inventory.models import StockTransaction
from products.models import Brand, Category, Product, Unit
from sales.models import Sale
from sales.services import cancel_sale, create_sale, post_sale

User = get_user_model()


class CustomerModelTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Electronics")
        self.unit = Unit.objects.create(name="Piece", short_name="pcs")
        self.brand = Brand.objects.create(name="ACME")
        self.product = Product.objects.create(
            name="Laptop",
            sku="LAP-001",
            category=self.category,
            unit=self.unit,
            brand=self.brand,
            purchase_price=Decimal("1000"),
            selling_price=Decimal("1200"),
            min_stock=Decimal("5"),
            opening_stock=Decimal("10"),
        )
        StockTransaction.objects.create(
            product=self.product,
            transaction_type=StockTransaction.OPENING,
            quantity=Decimal("10"),
            unit_cost=Decimal("1000"),
            note="Opening",
        )
        self.user = User.objects.create_user("tester", password="pass12345", role=User.Role.MANAGER)

    def test_codes_auto_generated_sequentially(self):
        c1 = Customer.objects.create(name="First", phone="01111111111")
        c2 = Customer.objects.create(name="Second", phone="02222222222")
        self.assertEqual(c1.customer_code, "CUS-0001")
        self.assertEqual(c2.customer_code, "CUS-0002")

    def test_code_unique(self):
        Customer.objects.create(name="First", phone="01111111111")
        with self.assertRaises(IntegrityError):
            Customer.objects.create(name="Duplicate", phone="02222222222", customer_code="CUS-0001")

    def test_negative_credit_limit_rejected_by_db(self):
        with self.assertRaises(IntegrityError):
            Customer.objects.create(name="Bad", phone="01111111111", credit_limit=Decimal("-1"))

    def test_soft_delete_vs_hard_delete(self):
        c = Customer.objects.create(name="Temp", phone="01111111111")
        c.is_active = False
        c.save(update_fields=["is_active"])
        self.assertEqual(Customer.objects.filter(pk=c.pk).count(), 1, "soft delete keeps the row")
        self.assertFalse(Customer.objects.get(pk=c.pk).is_active)

    def test_receivables_exclude_drafts_and_cancelled(self):
        customer = Customer.objects.create(name="A", phone="01111111111")
        draft = create_sale(None, customer, date.today(), [{"product": self.product, "quantity": Decimal("2"), "unit_price": Decimal("1200")}], tax_rate=Decimal("0"))
        self.assertEqual(customer.receivables, Decimal("0"), "drafts do not count")
        post_sale(draft)
        self.assertEqual(customer.receivables, Decimal("2400"))
        draft2 = create_sale(None, customer, date.today(), [{"product": self.product, "quantity": Decimal("2"), "unit_price": Decimal("1200")}], tax_rate=Decimal("0"))
        self.assertEqual(customer.receivables, Decimal("2400"), "new draft still excluded")
        post_sale(draft2)
        self.assertEqual(customer.receivables, Decimal("4800"))
        cancel_sale(draft, created_by=self.user)
        self.assertEqual(customer.receivables, Decimal("2400"), "cancelled sales drop out")

    def test_credit_available(self):
        customer = Customer.objects.create(name="A", phone="01111111111", credit_limit=Decimal("5000"))
        self.assertEqual(customer.credit_available, Decimal("5000"))
        sale = create_sale(None, customer, date.today(), [{"product": self.product, "quantity": Decimal("2"), "unit_price": Decimal("1200")}], tax_rate=Decimal("0"))
        post_sale(sale)
        self.assertEqual(customer.credit_available, Decimal("2600"))

    def test_customer_type_default(self):
        c = Customer.objects.create(name="A", phone="01111111111")
        self.assertEqual(c.customer_type, Customer.CustomerType.BUSINESS)


class CustomerViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("tester", password="pass12345", role=User.Role.MANAGER)
        self.client.login(username="tester", password="pass12345")
        self.customer = Customer.objects.create(name="Rashed Traders", phone="01711111111", credit_limit=Decimal("10000"))

    def test_list_filters_by_status(self):
        response = self.client.get("/customers/", {"status": "active"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rashed Traders")

    def test_ledger_page(self):
        response = self.client.get(f"/customers/{self.customer.pk}/ledger/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Opening balance")

    def test_create_with_new_fields(self):
        response = self.client.post(
            "/customers/create/",
            {
                "name": "New Co",
                "customer_type": "BUSINESS",
                "business_name": "New Co Ltd",
                "contact_person": "",
                "phone": "01722222222",
                "mobile": "01733333333",
                "email": "new@example.com",
                "address": "",
                "pan_vat_number": "123456789",
                "opening_balance": "0",
                "credit_limit": "5000",
                "notes": "VIP",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        c = Customer.objects.get(name="New Co")
        self.assertEqual(c.customer_code, "CUS-0002")
        self.assertEqual(c.pan_vat_number, "123456789")
        self.assertEqual(c.credit_limit, Decimal("5000"))
        self.assertEqual(c.mobile, "01733333333")

    def test_deactivate_and_reactivate(self):
        response = self.client.post(f"/customers/{self.customer.pk}/delete/")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Customer.objects.get(pk=self.customer.pk).is_active)
        response = self.client.post(f"/customers/{self.customer.pk}/activate/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Customer.objects.get(pk=self.customer.pk).is_active)

    def test_staff_cannot_delete_customer(self):
        staff = User.objects.create_user("staff1", password="pass12345", role=User.Role.STAFF)
        self.client.login(username="staff1", password="pass12345")
        self.assertEqual(self.client.get(f"/customers/{self.customer.pk}/delete/").status_code, 302)
        self.assertEqual(self.client.post(f"/customers/{self.customer.pk}/delete/").status_code, 302)
        self.assertTrue(Customer.objects.get(pk=self.customer.pk).is_active)