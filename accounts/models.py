from django.contrib.auth.base_user import AbstractBaseUser
from django.db import models
from django.db.models import Q

from accounts.managers import AuthUserManager
from utils.enums import UserRole
from branches.models import Branch


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False)
    extras = models.JSONField(default=dict)

    class Meta:
        abstract = True


class AuthUser(AbstractBaseUser, BaseModel):
    first_name = models.CharField(max_length=255, null=True, blank=True)
    last_name = models.CharField(max_length=255, null=True, blank=True)
    email = models.EmailField(max_length=255, unique=True, null=True, blank=True)
    user_number = models.CharField(max_length=255, null=True, blank=True)
    role = models.CharField(max_length=255, choices=UserRole.choices(), default=UserRole.STAFF.value)
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.PROTECT,)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    objects = AuthUserManager()

    class Meta:
        db_table = 'auth_user'
        constraints = [
            # Super Admins belong to no branch; every other role must belong to exactly one.
            models.CheckConstraint(
                condition=Q(role="super_admin", branch__isnull=True) | (~Q(role="super_admin") & Q(branch__isnull=False)),
                name="user_role_branch_consistency",
            )
        ]

    @property
    def is_super_admin(self):
        return self.role == UserRole.SUPER_ADMIN.value

    @property
    def is_branch_admin(self):
        return self.role == UserRole.BRANCH_ADMIN.value

    def has_perm(self, app_label):
        if self.is_active and self.is_superuser:
            return True
        return False

    def has_module_perms(self, app_label):
        if self.is_active and self.is_superuser:
            return True
        return False

