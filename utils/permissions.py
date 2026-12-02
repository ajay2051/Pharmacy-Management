from rest_framework.permissions import SAFE_METHODS, BasePermission
from accounts.models import AuthUser


class IsSuperAdmin(BasePermission):
    message = "Only Super Admins can perform this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_super_admin)


class IsAdminRole(BasePermission):
    """Super Admin or Branch Admin."""

    message = "Only Super Admins or Branch Admins can perform this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user.is_super_admin or user.is_branch_admin))


class CanManageUser(BasePermission):
    """Branch Admins may only modify Staff accounts inside their own branch."""

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_super_admin:
            return True
        if obj.branch_id != user.branch_id:
            return False
        return request.method in SAFE_METHODS or obj.role == AuthUser.role.STAFF
