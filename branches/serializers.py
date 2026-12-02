from rest_framework import serializers

from .models import Branch


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name", "code", "address", "phone", "is_active", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def to_internal_value(self, data):
        # Normalise before field validators run, so "dt " and "DT" are treated alike.
        if isinstance(data.get("code"), str):
            data = {**data.dict(), "code": data["code"].strip().upper()} if hasattr(data, "dict") else {**data, "code": data["code"].strip().upper()}
        return super().to_internal_value(data)