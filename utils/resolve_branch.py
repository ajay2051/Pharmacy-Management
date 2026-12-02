from rest_framework.exceptions import PermissionDenied, ValidationError


def resolve_branch_for_write(user, branch=None):
    """
    Decide which branch a write operation targets.

    * Super Admin must name the branch explicitly.
    * Branch Admin / Staff always operate on their own branch; naming a different one is rejected.
    """
    if user.is_super_admin:
        if branch is None:
            raise ValidationError({"branch": "This field is required for Super Admins."})
        target = branch
    else:
        if user.branch_id is None:
            raise PermissionDenied("Your account is not assigned to a branch.")
        if branch is not None and branch.pk != user.branch_id:
            raise PermissionDenied("You can only operate on your own branch.")
        target = user.branch
    if not target.is_active:
        raise ValidationError({"branch": "This branch is inactive."})
    return target