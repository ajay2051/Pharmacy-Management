from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from utils.testing import BaseAPITestCase, make_batch
from medicines.models import Medicine


class MedicineApiTests(BaseAPITestCase):
    def payload(self, **kw):
        base = {"sku": "amox250", "name": "Amoxicillin 250mg", "category": self.category.pk, "price": "6.75"}
        return {**base, **kw}

    def test_staff_can_read_but_not_write(self):
        c = self.as_user(self.staff_a)
        self.assertEqual(c.get("/api/medicines/").status_code, 200)
        self.assertEqual(c.post("/api/medicines/", self.payload(), format="json").status_code, 403)
        self.assertEqual(c.patch(f"/api/medicines/{self.para.pk}/", {"price": "1.00"}, format="json").status_code, 403)
        self.assertEqual(c.delete(f"/api/medicines/{self.para.pk}/").status_code, 403)

    def test_branch_admin_can_create_and_update_but_not_delete(self):
        c = self.as_user(self.admin_a)
        r = c.post("/api/medicines/", self.payload(), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["sku"], "AMOX250")
        pk = r.data["id"]
        self.assertEqual(c.patch(f"/api/medicines/{pk}/", {"price": "7.00"}, format="json").status_code, 200)
        self.assertEqual(c.delete(f"/api/medicines/{pk}/").status_code, 403)

    def test_super_admin_can_delete_unused_medicine(self):
        c = self.as_user(self.super_admin)
        pk = c.post("/api/medicines/", self.payload(), format="json").data["id"]
        self.assertEqual(c.delete(f"/api/medicines/{pk}/").status_code, 204)

    def test_delete_blocked_when_stock_exists(self):
        make_batch(self.branch_a, self.para)
        r = self.as_user(self.super_admin).delete(f"/api/medicines/{self.para.pk}/")
        self.assertEqual(r.status_code, 409)
        self.assertTrue(Medicine.objects.filter(pk=self.para.pk).exists())

    def test_validation(self):
        c = self.as_user(self.admin_a)
        self.assertEqual(c.post("/api/medicines/", self.payload(price="-1"), format="json").status_code, 400)
        self.assertEqual(c.post("/api/medicines/", self.payload(price="abc"), format="json").status_code, 400)
        self.assertEqual(c.post("/api/medicines/", self.payload(category=9999), format="json").status_code, 400)
        self.assertEqual(c.post("/api/medicines/", self.payload(sku="PARA500"), format="json").status_code, 400)  # duplicate

    def test_quantity_and_expiry_are_scoped_to_callers_branch(self):
        make_batch(self.branch_a, self.para, "A1", quantity=10, days=100)
        make_batch(self.branch_a, self.para, "A2", quantity=5, days=50)
        make_batch(self.branch_a, self.para, "OLD", quantity=99, days=-1)  # expired: not counted
        make_batch(self.branch_b, self.para, "B1", quantity=7, days=30)

        def row(user, **params):
            data = self.as_user(user).get("/api/medicines/", params).data["results"]
            return next(m for m in data if m["id"] == self.para.pk)

        a = row(self.staff_a)
        self.assertEqual(a["quantity"], 15)
        self.assertEqual(a["nearest_expiry"], str(timezone.localdate() + timedelta(days=50)))
        self.assertEqual(row(self.staff_b)["quantity"], 7)
        self.assertEqual(row(self.super_admin)["quantity"], 22)
        self.assertEqual(row(self.super_admin, branch=self.branch_b.pk)["quantity"], 7)

    def test_search_and_filters(self):
        c = self.as_user(self.staff_a)
        self.assertEqual(c.get("/api/medicines/", {"search": "ibuprofen"}).data["count"], 1)
        self.ibu.is_active = False
        self.ibu.save()
        self.assertEqual(c.get("/api/medicines/", {"is_active": "true"}).data["count"], 1)
        self.assertEqual(Decimal(c.get(f"/api/medicines/{self.para.pk}/").data["price"]), Decimal("2.50"))


class CategoryApiTests(BaseAPITestCase):
    URL = "/api/categories/"

    def test_everyone_can_read(self):
        for user in (self.staff_a, self.admin_a, self.super_admin):
            self.assertEqual(self.as_user(user).get(self.URL).status_code, 200)

    def test_staff_cannot_write(self):
        c = self.as_user(self.staff_a)
        self.assertEqual(c.post(self.URL, {"name": "Vitamins"}, format="json").status_code, 403)
        self.assertEqual(c.patch(f"{self.URL}{self.category.pk}/", {"name": "X"}, format="json").status_code, 403)
        self.assertEqual(c.delete(f"{self.URL}{self.category.pk}/").status_code, 403)

    def test_branch_admin_creates_and_renames_but_cannot_delete(self):
        c = self.as_user(self.admin_a)
        r = c.post(self.URL, {"name": "Vitamins"}, format="json")
        self.assertEqual(r.status_code, 201)
        pk = r.data["id"]
        self.assertEqual(c.patch(f"{self.URL}{pk}/", {"name": "Supplements"}, format="json").status_code, 200)
        self.assertEqual(c.delete(f"{self.URL}{pk}/").status_code, 403)

    def test_duplicate_and_blank_names_rejected(self):
        c = self.as_user(self.admin_a)
        self.assertEqual(c.post(self.URL, {"name": "Painkillers"}, format="json").status_code, 400)
        self.assertEqual(c.post(self.URL, {"name": ""}, format="json").status_code, 400)

    def test_category_in_use_cannot_be_deleted(self):
        r = self.as_user(self.super_admin).delete(f"{self.URL}{self.category.pk}/")
        self.assertEqual(r.status_code, 409)

    def test_unused_category_can_be_deleted_by_super_admin(self):
        from medicines.models import Category

        empty = Category.objects.create(name="Empty")
        self.assertEqual(self.as_user(self.super_admin).delete(f"{self.URL}{empty.pk}/").status_code, 204)