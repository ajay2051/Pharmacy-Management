"""Shared fixtures for the branches / medicines / inventory / billing test-suites (email-based AuthUser)."""
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from accounts.models import AuthUser
from branches.models import Branch
from inventory.models import StockBatch
from medicines.models import Category, Medicine

PASSWORD = "MyPassword123!"
SUPER_ADMIN, BRANCH_ADMIN, STAFF = "super_admin", "branch_admin", "staff"


def make_user(email, role, branch=None, **extra):
    user = AuthUser(email=email, role=role, branch=branch, **extra)
    user.set_password(PASSWORD)
    user.save()
    return user


def make_batch(branch, medicine, number="B1", quantity=10, days=365):
    return StockBatch.objects.create(
        branch=branch,
        medicine=medicine,
        batch_number=number,
        expiry_date=timezone.localdate() + timedelta(days=days),
        quantity=quantity,
    )


class FixturesMixin:
    """
    Two branches (DT, NS), a Super Admin, and a Branch Admin + Staff per branch,
    two medicines in one category. Available as self.<name> in every test.
    """

    def setUp(self):
        super().setUp()
        cache.clear()
        self.branch_a = Branch.objects.create(name="Downtown", code="DT")
        self.branch_b = Branch.objects.create(name="Northside", code="NS")
        self.super_admin = make_user("root@example.com", SUPER_ADMIN)
        self.admin_a = make_user("admin_a@example.com", BRANCH_ADMIN, self.branch_a)
        self.staff_a = make_user("staff_a@example.com", STAFF, self.branch_a)
        self.admin_b = make_user("admin_b@example.com", BRANCH_ADMIN, self.branch_b)
        self.staff_b = make_user("staff_b@example.com", STAFF, self.branch_b)
        self.category = Category.objects.create(name="Painkillers")
        self.para = Medicine.objects.create(sku="PARA500", name="Paracetamol 500mg", category=self.category, price=Decimal("2.50"))
        self.ibu = Medicine.objects.create(sku="IBU200", name="Ibuprofen 200mg", category=self.category, price=Decimal("4.00"))

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client


class BaseAPITestCase(FixturesMixin, APITestCase):
    pass


class BaseAPITransactionTestCase(FixturesMixin, APITransactionTestCase):
    pass