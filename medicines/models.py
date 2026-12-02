from django.db import models
from django.db.models import Q


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Medicine(models.Model):
    """
    Global catalogue entry. Quantity and expiry are NOT stored here: they live on
    ``inventory.StockBatch`` (per branch, per batch), so one medicine can have many
    batches with different expiry dates.
    """

    sku = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=150)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="medicines")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="medicine_price_non_negative"),
            models.UniqueConstraint(fields=["name", "category"], name="medicine_unique_name_per_category"),
        ]

    def __str__(self):
        return self.name