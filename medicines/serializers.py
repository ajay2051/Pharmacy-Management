from rest_framework import serializers

from .models import Category, Medicine


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class MedicineSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    # Annotated by the viewset, scoped to the caller's branch (or ?branch= for Super Admin).
    quantity = serializers.IntegerField(read_only=True, help_text="Unexpired units on hand in the caller's branch scope.")
    nearest_expiry = serializers.DateField(read_only=True, help_text="Earliest expiry among unexpired batches that still have stock.")

    class Meta:
        model = Medicine
        fields = ["id", "sku", "name", "category", "category_name", "price", "description", "is_active", "quantity", "nearest_expiry", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def validate_sku(self, value):
        return value.strip().upper()