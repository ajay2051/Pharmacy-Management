from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from utils.testing import BaseAPITestCase, make_batch
from inventory.models import StockBatch, StockMovement

URL = "/api/inventory/batches/"


class StockReceiveTests(BaseAPITestCase):
    def payload(self, **kw):
        base = {"medicine": self.para.pk, "batch_number": "LOT-1", "expiry_date": str(timezone.localdate() + timedelta(days=200)), "quantity": 40}
        return {**base, **kw}

    def test_branch_admin_receives_stock_and_movement_is_logged(self):
        r = self.as_user(self.admin_a).post(URL, self.payload(), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        batch = StockBatch.objects.get()
        self.assertEqual((batch.branch, batch.quantity), (self.branch_a, 40))
        m = StockMovement.objects.get()
        self.assertEqual((m.movement_type, m.quantity_change, m.quantity_after, m.created_by), ("RECEIPT", 40, 40, self.admin_a))

    def test_receiving_same_batch_increases_quantity(self):
        c = self.as_user(self.admin_a)
        c.post(URL, self.payload(), format="json")
        r = c.post(URL, self.payload(quantity=10), format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(StockBatch.objects.get().quantity, 50)
        self.assertEqual(StockMovement.objects.count(), 2)

    def test_same_batch_number_with_different_expiry_rejected(self):
        c = self.as_user(self.admin_a)
        c.post(URL, self.payload(), format="json")
        other = str(timezone.localdate() + timedelta(days=10))
        self.assertEqual(c.post(URL, self.payload(expiry_date=other), format="json").status_code, 400)
        self.assertEqual(StockBatch.objects.get().quantity, 40)

    def test_staff_cannot_modify_stock(self):
        c = self.as_user(self.staff_a)
        self.assertEqual(c.post(URL, self.payload(), format="json").status_code, 403)
        batch = make_batch(self.branch_a, self.para)
        self.assertEqual(c.post(f"{URL}{batch.pk}/adjust/", {"quantity_change": 5, "note": "x"}, format="json").status_code, 403)
        for method in (c.put, c.patch, c.delete):
            self.assertEqual(method(f"{URL}{batch.pk}/", {"quantity": 999}, format="json").status_code, 403)
        # Even admins have no way to overwrite quantity directly: only receive/adjust (ledgered) exist.
        for method in (self.as_user(self.admin_a).put, self.as_user(self.admin_a).patch, self.as_user(self.admin_a).delete):
            self.assertEqual(method(f"{URL}{batch.pk}/", {"quantity": 999}, format="json").status_code, 405)
        self.assertEqual(StockBatch.objects.get().quantity, 10)

    def test_branch_admin_cannot_touch_other_branch(self):
        r = self.as_user(self.admin_a).post(URL, self.payload(branch=self.branch_b.pk), format="json")
        self.assertEqual(r.status_code, 403)
        other = make_batch(self.branch_b, self.para)
        self.assertEqual(self.as_user(self.admin_a).post(f"{URL}{other.pk}/adjust/", {"quantity_change": 1, "note": "x"}, format="json").status_code, 404)
        self.assertEqual(self.as_user(self.admin_a).get(f"{URL}{other.pk}/").status_code, 404)

    def test_super_admin_must_name_branch(self):
        c = self.as_user(self.super_admin)
        self.assertEqual(c.post(URL, self.payload(), format="json").status_code, 400)
        self.assertEqual(c.post(URL, self.payload(branch=self.branch_b.pk), format="json").status_code, 201)

    def test_validation(self):
        c = self.as_user(self.admin_a)
        self.assertEqual(c.post(URL, self.payload(quantity=0), format="json").status_code, 400)
        self.assertEqual(c.post(URL, self.payload(quantity=-5), format="json").status_code, 400)
        self.assertEqual(c.post(URL, self.payload(expiry_date=str(timezone.localdate())), format="json").status_code, 400)  # expired
        self.assertEqual(c.post(URL, self.payload(batch_number="  "), format="json").status_code, 400)
        self.assertEqual(c.post(URL, self.payload(medicine=9999), format="json").status_code, 400)
        self.para.is_active = False
        self.para.save()
        self.assertEqual(c.post(URL, self.payload(), format="json").status_code, 400)
        self.assertEqual(StockBatch.objects.count(), 0)


class StockAdjustmentTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.batch = make_batch(self.branch_a, self.para, quantity=10)
        self.url = f"{URL}{self.batch.pk}/adjust/"

    def test_adjust_up_and_down_records_movements(self):
        c = self.as_user(self.admin_a)
        self.assertEqual(c.post(self.url, {"quantity_change": -4, "note": "damaged"}, format="json").data["quantity"], 6)
        self.assertEqual(c.post(self.url, {"quantity_change": 2, "note": "recount"}, format="json").data["quantity"], 8)
        self.assertEqual(list(StockMovement.objects.order_by("id").values_list("quantity_change", "quantity_after")), [(-4, 6), (2, 8)])

    def test_cannot_go_negative(self):
        r = self.as_user(self.admin_a).post(self.url, {"quantity_change": -11, "note": "oops"}, format="json")
        self.assertEqual(r.status_code, 409)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.quantity, 10)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_note_required_and_zero_rejected(self):
        c = self.as_user(self.admin_a)
        self.assertEqual(c.post(self.url, {"quantity_change": 1}, format="json").status_code, 400)
        self.assertEqual(c.post(self.url, {"quantity_change": 0, "note": "x"}, format="json").status_code, 400)


class InventoryIsolationTests(BaseAPITestCase):
    def test_lists_are_branch_scoped(self):
        a = make_batch(self.branch_a, self.para, "A")
        b = make_batch(self.branch_b, self.para, "B")
        ids = lambda user, url, **p: {x["id"] for x in self.as_user(user).get(url, p).data["results"]}
        self.assertEqual(ids(self.staff_a, URL), {a.pk})
        self.assertEqual(ids(self.admin_b, URL), {b.pk})
        self.assertEqual(ids(self.super_admin, URL), {a.pk, b.pk})
        self.assertEqual(ids(self.super_admin, URL, branch=self.branch_b.pk), {b.pk})
        # staff cannot widen scope with ?branch=
        self.assertEqual(ids(self.staff_a, URL, branch=self.branch_b.pk), {a.pk})

    def test_movements_are_branch_scoped_and_read_only(self):
        self.as_user(self.admin_a).post(URL, {"medicine": self.para.pk, "batch_number": "X", "expiry_date": str(timezone.localdate() + timedelta(days=9)), "quantity": 3}, format="json")
        self.assertEqual(self.as_user(self.staff_a).get("/api/inventory/movements/").data["count"], 1)
        self.assertEqual(self.as_user(self.staff_b).get("/api/inventory/movements/").data["count"], 0)
        self.assertEqual(self.as_user(self.admin_a).post("/api/inventory/movements/", {}, format="json").status_code, 405)

    def test_database_refuses_negative_quantity(self):
        batch = make_batch(self.branch_a, self.para, quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockBatch.objects.filter(pk=batch.pk).update(quantity=-1)

    def test_movements_are_immutable(self):
        batch = make_batch(self.branch_a, self.para)
        m = StockMovement.objects.create(branch=self.branch_a, medicine=self.para, batch=batch, movement_type="RECEIPT", quantity_change=1, quantity_after=1, created_by=self.admin_a)
        m.note = "tamper"
        with self.assertRaises(RuntimeError):
            m.save()


class MovementDetailTests(BaseAPITestCase):
    def test_movement_detail_is_branch_scoped(self):
        batch = make_batch(self.branch_a, self.para)
        m = StockMovement.objects.create(branch=self.branch_a, medicine=self.para, batch=batch, movement_type="RECEIPT", quantity_change=1, quantity_after=1, created_by=self.admin_a)
        url = f"/api/inventory/movements/{m.pk}/"
        self.assertEqual(self.as_user(self.staff_a).get(url).status_code, 200)
        self.assertEqual(self.as_user(self.staff_b).get(url).status_code, 404)
        self.assertEqual(self.as_user(self.super_admin).get(url).status_code, 200)

    def test_movement_filters(self):
        batch = make_batch(self.branch_a, self.para)
        c = self.as_user(self.admin_a)
        c.post(f"/api/inventory/batches/{batch.pk}/adjust/", {"quantity_change": 2, "note": "recount"}, format="json")
        self.assertEqual(c.get("/api/inventory/movements/", {"type": "ADJUSTMENT"}).data["count"], 1)
        self.assertEqual(c.get("/api/inventory/movements/", {"type": "SALE"}).data["count"], 0)
        self.assertEqual(c.get("/api/inventory/movements/", {"medicine": self.ibu.pk}).data["count"], 0)

    def test_super_admin_branch_filter_validation(self):
        r = self.as_user(self.super_admin).get(URL, {"branch": "abc"})
        self.assertEqual(r.status_code, 400)