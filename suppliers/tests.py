from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from products.models import Brand, Category, Product, Unit
from suppliers.models import Supplier

User = get_user_model()


class SupplierModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("admin_t", password="pass12345", role=User.Role.ADMIN) # type: ignore

    def test_create_supplier_auto_code(self):
        s = Supplier.objects.create(name="ABC Suppliers", phone="01700000001")
        self.assertEqual(s.supplier_code, "SUP-0001")
        s2 = Supplier.objects.create(name="XYZ Suppliers", phone="01700000002")
        self.assertEqual(s2.supplier_code, "SUP-0002")

    def test_create_supplier_with_custom_code(self):
        s = Supplier.objects.create(name="Custom", supplier_code="SUP-9999", phone="01700000003")
        self.assertEqual(s.supplier_code, "SUP-9999")

    def test_supplier_code_unique(self):
        Supplier.objects.create(name="A", phone="01700000004")
        with self.assertRaises(Exception):
            Supplier.objects.create(name="B", supplier_code="SUP-0001", phone="01700000005")

    def test_edit_supplier(self):
        s = Supplier.objects.create(name="Edit Me", phone="01700000006")
        s.name = "Edited"
        s.credit_limit = Decimal("1000")
        s.save()
        s.refresh_from_db() # type: ignore
        self.assertEqual(s.name, "Edited")
        self.assertEqual(s.credit_limit, Decimal("1000"))

    def test_deactivate_supplier(self):
        s = Supplier.objects.create(name="Deactivate Me", phone="01700000007")
        s.is_active = False
        s.save(update_fields=["is_active", "updated_at"])
        s.refresh_from_db()
        self.assertFalse(s.is_active)

    def test_outstanding_balance(self):
        s = Supplier.objects.create(name="Bal", phone="01700000008", opening_balance=Decimal("100"))
        self.assertEqual(s.outstanding_balance, Decimal("100"))


class SupplierViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin_v", password="pass12345", role=User.Role.ADMIN) # type: ignore
        self.staff = User.objects.create_user("staff_v", password="pass12345", role=User.Role.STAFF) # type: ignore
        self.category = Category.objects.create(name="C")
        self.unit = Unit.objects.create(name="Piece", short_name="pcs")
        self.brand = Brand.objects.create(name="B")
        self.product = Product.objects.create(
            name="P", sku="P-1", category=self.category, unit=self.unit, brand=self.brand,
            purchase_price=Decimal("10"), selling_price=Decimal("15"), opening_stock=Decimal("5"),
        )

    def test_supplier_list_shows_outstanding_and_status(self):
        self.client.force_login(self.admin)
        Supplier.objects.create(name="Visible", phone="01700000009", opening_balance=Decimal("50"))
        resp = self.client.get(reverse("suppliers:supplier_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Visible")

    def test_supplier_status_filter(self):
        self.client.force_login(self.admin)
        Supplier.objects.create(name="Active Sup", phone="01700000010")
        inactive = Supplier.objects.create(name="Inactive Sup", phone="01700000011")
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        resp = self.client.get(reverse("suppliers:supplier_list"), {"status": "inactive"})
        self.assertContains(resp, "Inactive Sup")
        self.assertNotContains(resp, "Active Sup")

    def test_soft_delete_deactivates(self):
        self.client.force_login(self.admin)
        s = Supplier.objects.create(name="To Deactivate", phone="01700000012")
        resp = self.client.post(reverse("suppliers:supplier_delete", args=[s.pk]))
        self.assertRedirects(resp, reverse("suppliers:supplier_list"))
        s.refresh_from_db()
        self.assertFalse(s.is_active)

    def test_unauthorized_staff_cannot_create_supplier(self):
        self.client.force_login(self.staff)
        resp = self.client.post(reverse("suppliers:supplier_create"), {"name": "Nope", "phone": "01700000013"})
        self.assertEqual(Supplier.objects.count(), 0)
        self.assertIn(resp.status_code, (302, 403))