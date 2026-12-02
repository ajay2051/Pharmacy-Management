from django.conf import settings
from django.db import models
from django.db.models import Q


class StockBatch(models.Model):
    """Stock of one medicine, in one branch, from one supplier batch (own expiry date)."""

    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="batches")
    medicine = models.ForeignKey("medicines.Medicine", on_delete=models.PROTECT, related_name="batches")
    batch_number = models.CharField(max_length=50)
    expiry_date = models.DateField()
    quantity = models.PositiveIntegerField(default=0)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["expiry_date", "id"]
        constraints = [
            models.UniqueConstraint(fields=["branch", "medicine", "batch_number"], name="uniq_batch_per_branch_medicine"),
            # Last line of defence: the database itself refuses negative stock.
            models.CheckConstraint(condition=Q(quantity__gte=0), name="stockbatch_quantity_non_negative"),
        ]
        indexes = [models.Index(fields=["branch", "medicine", "expiry_date"])]

    def __str__(self):
        return f"{self.medicine_id}/{self.batch_number}@{self.branch_id}: {self.quantity}"


class StockMovement(models.Model):
    """Append-only ledger of every change to a batch's quantity."""

    class Type(models.TextChoices):
        RECEIPT = "RECEIPT", "Stock received"
        SALE = "SALE", "Sale"
        ADJUSTMENT = "ADJUSTMENT", "Manual adjustment"

    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="stock_movements")
    medicine = models.ForeignKey("medicines.Medicine", on_delete=models.PROTECT, related_name="stock_movements")
    batch = models.ForeignKey(StockBatch, on_delete=models.PROTECT, related_name="movements")
    movement_type = models.CharField(max_length=12, choices=Type.choices)
    quantity_change = models.IntegerField()
    quantity_after = models.PositiveIntegerField()
    reference = models.CharField(max_length=60, blank=True, help_text="e.g. invoice number for sales")
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_movements")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(condition=~Q(quantity_change=0), name="stockmovement_change_non_zero")]
        indexes = [models.Index(fields=["branch", "medicine", "-created_at"]), models.Index(fields=["reference"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise RuntimeError("Stock movements are immutable.")
        super().save(*args, **kwargs)