import re

from rest_framework import serializers
from utils.enums import UserRole
from branches.models import Branch
from accounts.models import AuthUser

special_characters = set('@_!#$%^&*()<>?/\\|}{~:')


class AuthUserSerializers(serializers.ModelSerializer):
    """
    Serializer for the AuthUser model.

    Handles serialization and deserialization of AuthUser objects, including
    validation and creation of new users. The password field is write-only so
    it is never exposed in responses.
    """
    password = serializers.CharField(write_only=True)
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.filter(is_active=True), required=False, allow_null=True
    )

    class Meta:
        model = AuthUser
        fields = [
            "id",
            "first_name",
            "last_name",
            "email",
            "user_number",
            "password",
            "role",
            "branch",
            "is_active",
            "is_staff",
            "is_superuser",
            "created_at",
            "updated_at",
            "is_deleted",
            "extras",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def create(self, validated_data):
        """Create a new AuthUser using the manager's create_user."""
        return AuthUser.objects.create_user(**validated_data)

    def _validate_name(self, value, label):
        if value is None:
            return value

        if len(value) > 20:
            raise serializers.ValidationError(f"{label} must be at most 20 characters long.")

        if any(char in special_characters for char in value):
            raise serializers.ValidationError(f"{label} must contain only letters.")

        return value

    def validate_first_name(self, value):
        return self._validate_name(value, "First name")

    def validate_last_name(self, value):
        return self._validate_name(value, "Last name")

    def validate_password(self, value):
        if len(value) < 8 or len(value) > 16:
            raise serializers.ValidationError("Password must be 8 to 16 characters long.")

        if not any(char.isupper() for char in value):
            raise serializers.ValidationError("Password must contain at least one uppercase letter.")

        if not any(char in special_characters for char in value):
            raise serializers.ValidationError("Password must contain at least one special character.")

        return value

    def validate_email(self, value):
        if not value:
            return value

        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        if not re.match(pattern, value):
            raise serializers.ValidationError("Please enter a valid email address.")

        if len(value) > 50:
            raise serializers.ValidationError("Email must be at most 50 characters long.")

        return value

    def validate_country(self, value):
        if value and len(value) > 30:
            raise serializers.ValidationError("Country must be at most 30 characters long.")

        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        role = attrs.get("role", UserRole.STAFF.value)
        branch = attrs.get("branch")
        if role == UserRole.SUPER_ADMIN.value:
            if branch is not None:
                raise serializers.ValidationError({"branch": "Super Admins cannot belong to a branch."})
        elif branch is None:
            raise serializers.ValidationError({"branch": "This role must be assigned to a branch."})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        try:
            if instance.branch:
                data["branch"] = instance.branch.name if instance.branch else "No Branch"
        except AttributeError:
            data["branch"] = "No Branch"
        return data

