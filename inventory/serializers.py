from django.utils import timezone
from rest_framework import serializers

from branches.models import Branch
from utils.resolve_branch import resolve_branch_for_write
from medicines.models import Medicine

from .models import StockBatch, StockMovement


class StockBatchSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="medicine.name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    is_expired = serializers.SerializerMethodField()

    class Meta:
        model = StockBatch
        fields = ["id", "branch", "branch_code", "medicine", "medicine_name", "batch_number", "expiry_date", "quantity", "cost_price", "is_expired", "updated_at"]
        read_only_fields = fields

    def get_is_expired(self, obj) -> bool:
        return obj.expiry_date < timezone.localdate()


class StockReceiveSerializer(serializers.Serializer):
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False)
    medicine = serializers.PrimaryKeyRelatedField(queryset=Medicine.objects.all())
    batch_number = serializers.CharField(max_length=50)
    expiry_date = serializers.DateField()
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    cost_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")

    def validate_batch_number(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_expiry_date(self, value):
        if value <= timezone.localdate():
            raise serializers.ValidationError("Cannot receive stock that is already expired.")
        return value

    def validate_medicine(self, value):
        if not value.is_active:
            raise serializers.ValidationError("This medicine is inactive.")
        return value

    def validate(self, attrs):
        attrs["branch"] = resolve_branch_for_write(self.context["request"].user, attrs.get("branch"))
        return attrs


class StockAdjustSerializer(serializers.Serializer):
    quantity_change = serializers.IntegerField(help_text="Positive to add, negative to remove (e.g. damaged stock).")
    note = serializers.CharField(max_length=255, help_text="Reason for the adjustment (required for audit).")

    def validate_quantity_change(self, value):
        if value == 0:
            raise serializers.ValidationError("Must be non-zero.")
        return value


class StockMovementSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="medicine.name", read_only=True)
    batch_number = serializers.CharField(source="batch.batch_number", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = StockMovement
        fields = ["id", "branch", "medicine", "medicine_name", "batch", "batch_number", "movement_type", "quantity_change", "quantity_after", "reference", "note", "created_by_username", "created_at"]
        read_only_fields = fields