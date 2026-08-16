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
        return self.get_role_display() # type: ignore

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


class AuditLog(models.Model):
    """Append-only audit trail for critical business actions (purchase posted, cancelled, etc.)."""

    event = models.CharField(max_length=50)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    company = models.ForeignKey(
        "company.Company", on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs"
    )
    object_ref = models.CharField(max_length=200, blank=True)
    details = models.JSONField(default=dict, blank=True)
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["company", "event"])]

    def __str__(self):
        return f"{self.event} {self.object_ref}"

    @classmethod
    def record(cls, event, user=None, object_ref="", details=None, company=None, ip_address=None):
        return cls.objects.create(
            event=event,
            user=user,
            object_ref=object_ref,
            details=details or {},
            company=company,
            ip_address=ip_address,
        )