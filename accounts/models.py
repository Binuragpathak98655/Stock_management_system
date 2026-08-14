from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        MANAGER = "MANAGER", "Manager"
        ACCOUNTANT = "ACCOUNTANT", "Accountant"
        STAFF = "STAFF", "Staff"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STAFF)
    phone = models.CharField(max_length=20, blank=True)

    @property
    def role_label(self):
        return self.get_role_display()

    @property
    def can_manage_users(self):
        return self.role in (self.Role.ADMIN,)

    @property
    def can_manage_purchases(self):
        return self.role in (self.Role.ADMIN, self.Role.MANAGER, self.Role.ACCOUNTANT)

    @property
    def can_manage_sales(self):
        return self.role in (self.Role.ADMIN, self.Role.MANAGER, self.Role.STAFF)

    @property
    def can_manage_inventory(self):
        return self.role in (self.Role.ADMIN, self.Role.MANAGER)

    @property
    def can_manage_payments(self):
        return self.role in (self.Role.ADMIN, self.Role.MANAGER, self.Role.ACCOUNTANT)

    @property
    def can_view_reports(self):
        return self.role in (self.Role.ADMIN, self.Role.MANAGER, self.Role.ACCOUNTANT)