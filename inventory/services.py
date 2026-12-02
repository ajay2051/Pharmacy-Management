"""
Stock write operations. Every function takes row locks (SELECT ... FOR UPDATE) inside a
transaction so concurrent requests serialise per batch and quantities can never be lost or
go negative.
"""
from django.db import transaction
from rest_framework.exceptions import ValidationError

from utils.exceptions import InsufficientStock

from .models import StockBatch, StockMovement


@transaction.atomic
def receive_stock(*, user, branch, medicine, batch_number, expiry_date, quantity, cost_price=None, note=""):
    batch, created = StockBatch.objects.select_for_update().get_or_create(
        branch=branch,
        medicine=medicine,
        batch_number=batch_number,
        defaults={"expiry_date": expiry_date, "quantity": 0, "cost_price": cost_price},
    )
    if not created:
        if batch.expiry_date != expiry_date:
            raise ValidationError({"expiry_date": f"Batch '{batch_number}' already exists with expiry {batch.expiry_date}."})
        if cost_price is not None:
            batch.cost_price = cost_price

    batch.quantity += quantity
    batch.save()
    StockMovement.objects.create(
        branch=branch,
        medicine=medicine,
        batch=batch,
        movement_type=StockMovement.Type.RECEIPT,
        quantity_change=quantity,
        quantity_after=batch.quantity,
        note=note,
        created_by=user,
    )
    return batch


@transaction.atomic
def adjust_stock(*, user, batch_id, quantity_change, note):
    batch = StockBatch.objects.select_for_update().get(pk=batch_id)
    new_quantity = batch.quantity + quantity_change
    if new_quantity < 0:
        raise InsufficientStock(
            {"detail": "Adjustment would make stock negative.", "available": batch.quantity, "requested_change": quantity_change}
        )
    batch.quantity = new_quantity
    batch.save(update_fields=["quantity", "updated_at"])
    StockMovement.objects.create(
        branch=batch.branch,
        medicine=batch.medicine,
        batch=batch,
        movement_type=StockMovement.Type.ADJUSTMENT,
        quantity_change=quantity_change,
        quantity_after=new_quantity,
        note=note,
        created_by=user,
    )
    return batch