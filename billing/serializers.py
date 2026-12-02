from decimal import Decimal

from rest_framework import serializers

from branches.models import Branch
from medicines.models import Medicine

from .models import Invoice, InvoiceItem


class InvoiceItemInputSerializer(serializers.Serializer):
    medicine = serializers.PrimaryKeyRelatedField(queryset=Medicine.objects.all())
    quantity = serializers.IntegerField(min_value=1, max_value=100_000)

    def validate_medicine(self, value):
        if not value.is_active:
            raise serializers.ValidationError("This medicine is inactive.")
        return value


class InvoiceCreateSerializer(serializers.Serializer):
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False, help_text="Required for Super Admin only.")
    customer_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False, default=Decimal("0.00"))
    idempotency_key = serializers.CharField(max_length=100, required=False, allow_null=True, help_text="Or send an Idempotency-Key header.")
    items = InvoiceItemInputSerializer(many=True, allow_empty=False)

    def validate_items(self, value):
        if len(value) > 100:
            raise serializers.ValidationError("An invoice can contain at most 100 lines.")
        return value


class InvoiceItemSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="medicine.name", read_only=True)
    batch_number = serializers.CharField(source="batch.batch_number", read_only=True)
    expiry_date = serializers.DateField(source="batch.expiry_date", read_only=True)

    class Meta:
        model = InvoiceItem
        fields = ["id", "medicine", "medicine_name", "batch", "batch_number", "expiry_date", "quantity", "unit_price", "line_total"]
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    items = InvoiceItemSerializer(many=True, read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = Invoice
        fields = ["id", "invoice_number", "branch", "branch_code", "customer_name", "subtotal", "discount", "total", "created_by_username", "created_at", "items"]
        read_only_fields = fields