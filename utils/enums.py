from enum import Enum


class UserRole(Enum):
    STAFF = "staff"
    SUPER_ADMIN = "super_admin"
    BRANCH_ADMIN = "branch_admin"


    @classmethod
    def choices(cls):
        return [(key.value, key.name) for key in cls]

