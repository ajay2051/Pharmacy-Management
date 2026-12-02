from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Invoice(models.Model):
    invoice_number = models.CharField(max_length=40, unique=True)
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="invoices")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="invoices")
    customer_name = models.CharField(max_length=120, blank=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    # Client-supplied key making POST retries safe (no double deduction).
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="uniq_invoice_idempotency_key_per_branch",
            ),
            models.CheckConstraint(condition=Q(discount__gte=0) & Q(discount__lte=F("subtotal")), name="invoice_discount_valid"),
            models.CheckConstraint(condition=Q(total=F("subtotal") - F("discount")), name="invoice_total_consistent"),
        ]

    def __str__(self):
        return self.invoice_number


class InvoiceItem(models.Model):
    """One row per batch consumed (a line may span batches because stock is sold first-expiry-first-out)."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    medicine = models.ForeignKey("medicines.Medicine", on_delete=models.PROTECT, related_name="invoice_items")
    batch = models.ForeignKey("inventory.StockBatch", on_delete=models.PROTECT, related_name="invoice_items")
    movement = models.OneToOneField("inventory.StockMovement", on_delete=models.PROTECT, related_name="invoice_item")
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)  # price snapshot at sale time
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="invoiceitem_quantity_positive"),
            models.CheckConstraint(condition=Q(line_total=F("unit_price") * F("quantity")), name="invoiceitem_line_total_consistent"),
        ]