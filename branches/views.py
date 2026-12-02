from rest_framework import generics
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated

from utils.permissions import IsSuperAdmin
from utils.swagger import api_doc

from .models import Branch
from .serializers import BranchSerializer

TAG = "Branches"


class BranchQuerysetMixin:
    """Super Admin sees every branch; everyone else only their own."""

    queryset = Branch.objects.all()
    serializer_class = BranchSerializer

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method in SAFE_METHODS else [IsSuperAdmin()]

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return qs.none()
        user = self.request.user
        return qs if user.is_super_admin else qs.filter(pk=user.branch_id)


class BranchListCreateView(BranchQuerysetMixin, generics.ListCreateAPIView):
    """List branches (own branch only, unless Super Admin) or create one (Super Admin only)."""

    @api_doc(
        operation_id="list_branches",
        description="List branches. Super Admin: all branches. Branch Admin / Staff: only their own branch.",
        tag=TAG,
        success=BranchSerializer(many=True),
        errors=(401,),
    )
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)

    @api_doc(
        operation_id="create_branch",
        description="Create a branch (Super Admin only). `code` is upper-cased automatically and must be unique.",
        tag=TAG,
        request_body=BranchSerializer,
        success=BranchSerializer,
        success_status=201,
        errors=(400, 401, 403),
    )
    def post(self, request, *args, **kwargs):
        return self.create(request, *args, **kwargs)


class BranchDetailView(BranchQuerysetMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a single branch."""

    @api_doc(operation_id="retrieve_branch", description="Retrieve a branch.", tag=TAG, success=BranchSerializer, errors=(401, 404))
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)

    @api_doc(operation_id="update_branch", description="Replace a branch (Super Admin only).", tag=TAG, request_body=BranchSerializer, success=BranchSerializer, errors=(400, 401, 403, 404))
    def put(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    @api_doc(operation_id="partial_update_branch", description="Partially update a branch, e.g. deactivate it with `is_active=false` (Super Admin only).", tag=TAG, request_body=BranchSerializer, success=BranchSerializer, errors=(400, 401, 403, 404))
    def patch(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    @api_doc(
        operation_id="delete_branch",
        description="Delete a branch (Super Admin only). Returns 409 if the branch still has users, stock or invoices - deactivate it instead.",
        tag=TAG,
        success="Deleted",
        success_status=204,
        errors=(401, 403, 404, 409),
    )
    def delete(self, request, *args, **kwargs):
        return self.destroy(request, *args, **kwargs)