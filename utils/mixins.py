from rest_framework.exceptions import ValidationError


class BranchScopedMixin:
    """
    Restrict a viewset's queryset to the caller's branch.

    Super Admins see every branch and may narrow with ``?branch=<id>``.
    Everyone else is pinned to their own branch, so other branches' rows simply
    do not exist for them (404 rather than 403, which avoids leaking existence).
    """

    branch_field = "branch"

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return qs.none()
        user = self.request.user
        if user.is_super_admin:
            branch_id = self.request.query_params.get("branch")
            if branch_id:
                if not branch_id.isdigit():
                    raise ValidationError({"branch": "Must be an integer id."})
                qs = qs.filter(**{f"{self.branch_field}_id": int(branch_id)})
            return qs
        return qs.filter(**{f"{self.branch_field}_id": user.branch_id})