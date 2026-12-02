"""
Sale processing.

Concurrency / integrity strategy
--------------------------------
* Everything happens in ONE ``transaction.atomic`` block: any error rolls back the invoice,
  the stock deductions and the movements together.
* Batches are locked with ``SELECT ... FOR UPDATE``. Medicines are processed in ascending id and
  batches in (expiry, id) order, so two concurrent sales always lock rows in the same order
  (no deadlocks) and the second sale waits, then sees the already-reduced quantity.
* Stock is taken first-expiry-first-out and expired batches are never sold.
* ``idempotency_key`` + a partial unique index make client retries safe: a replay returns the
  original invoice and does not deduct stock again.
* A CHECK constraint (quantity >= 0) backs all of this up at the database level.
"""
import uuid
from collections import defaultdict
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from utils.exceptions import InsufficientStock
from inventory.models import StockBatch, StockMovement
from medicines.models import Medicine

from .models import Invoice, InvoiceItem

CENT = Decimal("0.01")


def _new_invoice_number(branch):
    return f"INV-{branch.code}-{timezone.localdate():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def _existing(branch, key):
    return Invoice.objects.filter(branch=branch, idempotency_key=key).first() if key else None


def create_invoice(*, user, branch, items, customer_name="", discount=Decimal("0.00"), idempotency_key=None):
    """Return ``(invoice, created)``. ``created`` is False when an idempotent replay hit an existing invoice."""
    existing = _existing(branch, idempotency_key)
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            invoice = _create_invoice(user, branch, items, customer_name, discount, idempotency_key)
        return invoice, True
    except (IntegrityError, InsufficientStock):
        # A concurrent request with the same key may have won the race (and consumed the stock).
        existing = _existing(branch, idempotency_key)
        if existing:
            return existing, False
        raise


def _create_invoice(user, branch, items, customer_name, discount, idempotency_key):
    wanted = defaultdict(int)  # merge duplicate lines of the same medicine
    for line in items:
        wanted[line["medicine"].pk] += line["quantity"]

    medicines = Medicine.objects.in_bulk(wanted.keys())
    for mid in wanted:
        if mid not in medicines or not medicines[mid].is_active:
            raise ValidationError({"items": f"Medicine {mid} is not available for sale."})

    today = timezone.localdate()
    plan, shortages = [], []
    for mid in sorted(wanted):
        medicine, needed = medicines[mid], wanted[mid]
        batches = list(
            StockBatch.objects.select_for_update()
            .filter(branch=branch, medicine_id=mid, quantity__gt=0, expiry_date__gte=today)
            .order_by("expiry_date", "id")
        )
        available = sum(b.quantity for b in batches)
        if available < needed:
            shortages.append({"medicine": mid, "name": medicine.name, "requested": needed, "available": available})
            continue
        remaining = needed
        for batch in batches:
            if remaining == 0:
                break
            take = min(batch.quantity, remaining)
            plan.append((medicine, batch, take))
            remaining -= take

    if shortages:
        raise InsufficientStock({"detail": "Insufficient stock for one or more medicines.", "shortages": shortages})

    subtotal = sum((m.price * qty for m, _, qty in plan), Decimal("0.00")).quantize(CENT)
    if discount > subtotal:
        raise ValidationError({"discount": "Discount cannot exceed the subtotal."})

    invoice = Invoice.objects.create(
        invoice_number=_new_invoice_number(branch),
        branch=branch,
        created_by=user,
        customer_name=customer_name,
        subtotal=subtotal,
        discount=discount,
        total=subtotal - discount,
        idempotency_key=idempotency_key,
    )

    for medicine, batch, qty in plan:
        batch.quantity -= qty
        batch.save(update_fields=["quantity", "updated_at"])
        movement = StockMovement.objects.create(
            branch=branch,
            medicine=medicine,
            batch=batch,
            movement_type=StockMovement.Type.SALE,
            quantity_change=-qty,
            quantity_after=batch.quantity,
            reference=invoice.invoice_number,
            created_by=user,
        )
        InvoiceItem.objects.create(
            invoice=invoice,
            medicine=medicine,
            batch=batch,
            movement=movement,
            quantity=qty,
            unit_price=medicine.price,
            line_total=medicine.price * qty,
        )
    return invoice