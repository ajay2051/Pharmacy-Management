import threading
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connections
from django.utils import timezone

from billing.models import Invoice, InvoiceItem
from utils.testing import BaseAPITestCase, BaseAPITransactionTestCase, make_batch
from inventory.models import StockBatch, StockMovement

URL = "/api/invoices/"


def qty(batch):
    batch.refresh_from_db()
    return batch.quantity


class InvoiceCreationTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.para_batch = make_batch(self.branch_a, self.para, "P1", quantity=20)
        self.ibu_batch = make_batch(self.branch_a, self.ibu, "I1", quantity=10)

    def sell(self, user=None, **extra):
        body = {"customer_name": "Walk-in", "items": [{"medicine": self.para.pk, "quantity": 4}, {"medicine": self.ibu.pk, "quantity": 3}], **extra}
        return self.as_user(user or self.staff_a).post(URL, body, format="json")

    def test_multi_item_invoice_totals_and_stock_deduction(self):
        r = self.sell()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Decimal(r.data["subtotal"]), Decimal("22.00"))  # 4*2.50 + 3*4.00
        self.assertEqual(Decimal(r.data["total"]), Decimal("22.00"))
        self.assertEqual(len(r.data["items"]), 2)
        self.assertEqual(qty(self.para_batch), 16)
        self.assertEqual(qty(self.ibu_batch), 7)
        self.assertEqual(Invoice.objects.get().created_by, self.staff_a)

    def test_discount_applied(self):
        r = self.sell(discount="2.00")
        self.assertEqual((Decimal(r.data["subtotal"]), Decimal(r.data["discount"]), Decimal(r.data["total"])), (Decimal("22.00"), Decimal("2.00"), Decimal("20.00")))

    def test_discount_cannot_exceed_subtotal_and_nothing_changes(self):
        self.assertEqual(self.sell(discount="22.01").status_code, 400)
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(qty(self.para_batch), 20)

    def test_stock_movements_recorded_with_invoice_reference(self):
        r = self.sell()
        sales = StockMovement.objects.filter(movement_type="SALE")
        self.assertEqual(sales.count(), 2)
        self.assertTrue(all(m.reference == r.data["invoice_number"] and m.quantity_change < 0 for m in sales))

    def test_duplicate_lines_are_merged_for_stock_check(self):
        body = {"items": [{"medicine": self.para.pk, "quantity": 12}, {"medicine": self.para.pk, "quantity": 12}]}
        r = self.as_user(self.staff_a).post(URL, body, format="json")
        self.assertEqual(r.status_code, 409)  # 24 > 20 even though each line alone fits
        self.assertEqual(qty(self.para_batch), 20)

    def test_sells_earliest_expiry_first_across_batches(self):
        self.para_batch.delete()
        late = make_batch(self.branch_a, self.para, "LATE", quantity=10, days=300)
        soon = make_batch(self.branch_a, self.para, "SOON", quantity=5, days=30)
        r = self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.para.pk, "quantity": 8}]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((qty(soon), qty(late)), (0, 7))
        self.assertEqual(Decimal(r.data["subtotal"]), Decimal("20.00"))
        self.assertEqual(sorted(i["quantity"] for i in r.data["items"]), [3, 5])

    def test_expired_stock_is_never_sold(self):
        self.para_batch.delete()
        expired = make_batch(self.branch_a, self.para, "OLD", quantity=50, days=-1)
        r = self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.para.pk, "quantity": 1}]}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(qty(expired), 50)

    def test_insufficient_stock_rolls_back_everything(self):
        body = {"items": [{"medicine": self.para.pk, "quantity": 5}, {"medicine": self.ibu.pk, "quantity": 11}]}  # 2nd line fails
        r = self.as_user(self.staff_a).post(URL, body, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(int(r.data["shortages"][0]["available"]), 10)
        self.assertEqual((qty(self.para_batch), qty(self.ibu_batch)), (20, 10))
        self.assertEqual((Invoice.objects.count(), InvoiceItem.objects.count()), (0, 0))
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_exact_stock_can_be_sold_down_to_zero_but_not_below(self):
        self.assertEqual(self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.ibu.pk, "quantity": 10}]}, format="json").status_code, 201)
        self.assertEqual(qty(self.ibu_batch), 0)
        self.assertEqual(self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.ibu.pk, "quantity": 1}]}, format="json").status_code, 409)

    def test_unexpected_failure_mid_transaction_leaves_no_partial_data(self):
        with mock.patch("billing.services.InvoiceItem.objects.create", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.para.pk, "quantity": 5}]}, format="json")
        self.assertEqual(qty(self.para_batch), 20)
        self.assertEqual((Invoice.objects.count(), StockMovement.objects.count()), (0, 0))

    def test_input_validation(self):
        c = self.as_user(self.staff_a)
        self.assertEqual(c.post(URL, {"items": []}, format="json").status_code, 400)
        self.assertEqual(c.post(URL, {}, format="json").status_code, 400)
        self.assertEqual(c.post(URL, {"items": [{"medicine": self.para.pk, "quantity": 0}]}, format="json").status_code, 400)
        self.assertEqual(c.post(URL, {"items": [{"medicine": self.para.pk, "quantity": -2}]}, format="json").status_code, 400)
        self.assertEqual(c.post(URL, {"items": [{"medicine": 9999, "quantity": 1}]}, format="json").status_code, 400)
        self.assertEqual(c.post(URL, {"items": [{"medicine": self.para.pk, "quantity": 1}], "discount": "-1"}, format="json").status_code, 400)
        self.ibu.is_active = False
        self.ibu.save()
        self.assertEqual(c.post(URL, {"items": [{"medicine": self.ibu.pk, "quantity": 1}]}, format="json").status_code, 400)
        self.assertEqual(Invoice.objects.count(), 0)

    def test_idempotency_key_prevents_double_deduction(self):
        c = self.as_user(self.staff_a)
        body = {"items": [{"medicine": self.para.pk, "quantity": 5}]}
        first = c.post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY="order-123")
        second = c.post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY="order-123")
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual(first.data["id"], second.data["id"])
        self.assertEqual(qty(self.para_batch), 15)
        self.assertEqual(Invoice.objects.count(), 1)

    def test_idempotent_replay_survives_stock_running_out(self):
        c = self.as_user(self.staff_a)
        body = {"items": [{"medicine": self.ibu.pk, "quantity": 10}], "idempotency_key": "k1"}
        self.assertEqual(c.post(URL, body, format="json").status_code, 201)
        self.assertEqual(c.post(URL, body, format="json").status_code, 200)  # not a 409

    def test_totals_are_exact_with_decimals(self):
        self.para.price = Decimal("0.10")
        self.para.save()
        r = self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.para.pk, "quantity": 3}]}, format="json")
        self.assertEqual(Decimal(r.data["total"]), Decimal("0.30"))


class InvoiceAuthorizationTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.a_batch = make_batch(self.branch_a, self.para, quantity=10)
        self.b_batch = make_batch(self.branch_b, self.para, quantity=10)
        self.body = {"items": [{"medicine": self.para.pk, "quantity": 1}]}

    def test_staff_sells_from_own_branch_only(self):
        r = self.as_user(self.staff_a).post(URL, self.body, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((qty(self.a_batch), qty(self.b_batch)), (9, 10))
        r = self.as_user(self.staff_a).post(URL, {**self.body, "branch": self.branch_b.pk}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(qty(self.b_batch), 10)

    def test_cannot_sell_other_branch_stock_even_if_own_has_none(self):
        self.a_batch.quantity = 0
        self.a_batch.save()
        self.assertEqual(self.as_user(self.staff_a).post(URL, self.body, format="json").status_code, 409)
        self.assertEqual(qty(self.b_batch), 10)

    def test_super_admin_must_specify_branch(self):
        c = self.as_user(self.super_admin)
        self.assertEqual(c.post(URL, self.body, format="json").status_code, 400)
        self.assertEqual(c.post(URL, {**self.body, "branch": self.branch_b.pk}, format="json").status_code, 201)
        self.assertEqual(qty(self.b_batch), 9)

    def test_invoice_visibility_is_branch_scoped(self):
        inv_a = self.as_user(self.staff_a).post(URL, self.body, format="json").data
        inv_b = self.as_user(self.staff_b).post(URL, self.body, format="json").data
        self.assertEqual({i["id"] for i in self.as_user(self.admin_a).get(URL).data["results"]}, {inv_a["id"]})
        self.assertEqual(self.as_user(self.staff_a).get(f"{URL}{inv_b['id']}/").status_code, 404)
        self.assertEqual(self.as_user(self.super_admin).get(URL).data["count"], 2)
        self.assertEqual(self.as_user(self.super_admin).get(URL, {"branch": self.branch_b.pk}).data["count"], 1)

    def test_invoices_are_immutable(self):
        inv = self.as_user(self.staff_a).post(URL, self.body, format="json").data
        for user in (self.staff_a, self.super_admin):
            c = self.as_user(user)
            self.assertEqual(c.delete(f"{URL}{inv['id']}/").status_code, 405)
            self.assertEqual(c.patch(f"{URL}{inv['id']}/", {"total": "0"}, format="json").status_code, 405)

    def test_anonymous_cannot_sell(self):
        from rest_framework.test import APIClient

        self.assertEqual(APIClient().post(URL, self.body, format="json").status_code, 401)


class ConcurrentSalesTests(BaseAPITransactionTestCase):
    """Real threads against PostgreSQL: row locks must serialise competing sales."""

    def _run_parallel(self, n, fn):
        barrier = threading.Barrier(n)
        results = [None] * n

        def worker(i):
            try:
                barrier.wait()
                results[i] = fn(i)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        return results

    def test_simultaneous_sales_never_oversell(self):
        batch = make_batch(self.branch_a, self.para, quantity=10)
        body = {"items": [{"medicine": self.para.pk, "quantity": 3}]}
        codes = self._run_parallel(8, lambda i: self.as_user(self.staff_a).post(URL, body, format="json").status_code)

        self.assertEqual(sorted(codes), [201, 201, 201] + [409] * 5)  # floor(10/3) = 3 succeed
        self.assertEqual(qty(batch), 1)
        self.assertEqual(Invoice.objects.count(), 3)
        sold = sum(-m.quantity_change for m in StockMovement.objects.filter(movement_type="SALE"))
        self.assertEqual(sold, 9)
        self.assertEqual(StockBatch.objects.get().quantity, 10 - sold)

    def test_simultaneous_sales_across_batches_and_medicines_do_not_deadlock(self):
        make_batch(self.branch_a, self.para, "P1", quantity=6, days=30)
        make_batch(self.branch_a, self.para, "P2", quantity=6, days=60)
        make_batch(self.branch_a, self.ibu, "I1", quantity=12)
        # Lines deliberately given in opposite orders.
        orders = [
            [{"medicine": self.para.pk, "quantity": 2}, {"medicine": self.ibu.pk, "quantity": 2}],
            [{"medicine": self.ibu.pk, "quantity": 2}, {"medicine": self.para.pk, "quantity": 2}],
        ]
        codes = self._run_parallel(6, lambda i: self.as_user(self.staff_a).post(URL, {"items": orders[i % 2]}, format="json").status_code)
        self.assertEqual(codes, [201] * 6)
        self.assertEqual(sum(b.quantity for b in StockBatch.objects.filter(medicine=self.para)), 0)
        self.assertEqual(sum(b.quantity for b in StockBatch.objects.filter(medicine=self.ibu)), 0)

    def test_concurrent_retries_with_same_idempotency_key_deduct_once(self):
        batch = make_batch(self.branch_a, self.para, quantity=10)
        body = {"items": [{"medicine": self.para.pk, "quantity": 4}]}
        results = self._run_parallel(5, lambda i: self.as_user(self.staff_a).post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY="same"))
        self.assertEqual(sorted(r.status_code for r in results), [200, 200, 200, 200, 201])
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(qty(batch), 6)


class InvoiceDetailTests(BaseAPITestCase):
    def test_detail_contains_line_items_with_price_snapshot(self):
        make_batch(self.branch_a, self.para, quantity=10)
        inv = self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.para.pk, "quantity": 2}]}, format="json").data
        self.para.price = Decimal("9.99")  # later price change must not alter the invoice
        self.para.save()
        r = self.as_user(self.admin_a).get(f"{URL}{inv['id']}/")
        self.assertEqual(r.status_code, 200)
        item = r.data["items"][0]
        self.assertEqual((Decimal(item["unit_price"]), Decimal(item["line_total"])), (Decimal("2.50"), Decimal("5.00")))
        self.assertEqual(item["medicine_name"], "Paracetamol 500mg")

    def test_search_by_invoice_number_and_customer(self):
        make_batch(self.branch_a, self.para, quantity=10)
        c = self.as_user(self.staff_a)
        inv = c.post(URL, {"customer_name": "Alice Example", "items": [{"medicine": self.para.pk, "quantity": 1}]}, format="json").data
        self.assertEqual(c.get(URL, {"search": "Alice"}).data["count"], 1)
        self.assertEqual(c.get(URL, {"search": inv["invoice_number"]}).data["count"], 1)
        self.assertEqual(c.get(URL, {"search": "nobody"}).data["count"], 0)

    def test_idempotency_key_is_scoped_per_branch(self):
        make_batch(self.branch_a, self.para, quantity=10)
        make_batch(self.branch_b, self.para, quantity=10)
        body = {"items": [{"medicine": self.para.pk, "quantity": 1}]}
        a = self.as_user(self.staff_a).post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY="same-key")
        b = self.as_user(self.staff_b).post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY="same-key")
        self.assertEqual((a.status_code, b.status_code), (201, 201))
        self.assertNotEqual(a.data["id"], b.data["id"])

    def test_overlong_idempotency_key_rejected(self):
        make_batch(self.branch_a, self.para, quantity=10)
        r = self.as_user(self.staff_a).post(URL, {"items": [{"medicine": self.para.pk, "quantity": 1}]}, format="json", HTTP_IDEMPOTENCY_KEY="k" * 101)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Invoice.objects.count(), 0)