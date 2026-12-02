from django.db.models import Min, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_yasg import openapi
from rest_framework import filters, generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated

from utils.permissions import IsAdminRole, IsSuperAdmin
from utils.swagger import BRANCH_PARAM, api_doc

from .models import Category, Medicine
from .serializers import CategorySerializer, MedicineSerializer


class CatalogPermissionMixin:
    """Read: any authenticated user. Create/update: Super Admin + Branch Admin. Delete: Super Admin."""

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        if self.request.method == "DELETE":
            return [IsSuperAdmin()]
        return [IsAdminRole()]


# ----------------------------------------------------------------------------- categories
class CategoryQuerysetMixin(CatalogPermissionMixin):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer


class CategoryListCreateView(CategoryQuerysetMixin, generics.ListCreateAPIView):
    filter_backends = [filters.SearchFilter]
    search_fields = ["name"]

    @api_doc(operation_id="list_categories", description="List medicine categories.", tag="Categories", success=CategorySerializer(many=True), errors=(401,))
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)

    @api_doc(operation_id="create_category", description="Create a category (Super Admin / Branch Admin).", tag="Categories", request_body=CategorySerializer, success=CategorySerializer, success_status=201, errors=(400, 401, 403))
    def post(self, request, *args, **kwargs):
        return self.create(request, *args, **kwargs)


class CategoryDetailView(CategoryQuerysetMixin, generics.RetrieveUpdateDestroyAPIView):
    @api_doc(operation_id="retrieve_category", description="Retrieve a category.", tag="Categories", success=CategorySerializer, errors=(401, 404))
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)

    @api_doc(operation_id="update_category", description="Replace a category (Super Admin / Branch Admin).", tag="Categories", request_body=CategorySerializer, success=CategorySerializer, errors=(400, 401, 403, 404))
    def put(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    @api_doc(operation_id="partial_update_category", description="Partially update a category (Super Admin / Branch Admin).", tag="Categories", request_body=CategorySerializer, success=CategorySerializer, errors=(400, 401, 403, 404))
    def patch(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    @api_doc(operation_id="delete_category", description="Delete a category (Super Admin). 409 if medicines still use it.", tag="Categories", success="Deleted", success_status=204, errors=(401, 403, 404, 409))
    def delete(self, request, *args, **kwargs):
        return self.destroy(request, *args, **kwargs)


# ----------------------------------------------------------------------------- medicines
class MedicineQuerysetMixin(CatalogPermissionMixin):
    queryset = Medicine.objects.select_related("category")
    serializer_class = MedicineSerializer

    def get_queryset(self):
        qs = super().get_queryset().order_by("name", "id")  # aggregates drop Meta.ordering
        if getattr(self, "swagger_fake_view", False):
            return qs.none()
        user = self.request.user
        params = self.request.query_params

        branch_id = user.branch_id
        if user.is_super_admin:
            raw = params.get("branch")
            if raw is not None and not raw.isdigit():
                raise ValidationError({"branch": "Must be an integer id."})
            branch_id = int(raw) if raw else None

        today = timezone.localdate()
        in_scope = Q(batches__expiry_date__gte=today)
        if branch_id is not None:
            in_scope &= Q(batches__branch_id=branch_id)
        qs = qs.annotate(
            quantity=Coalesce(Sum("batches__quantity", filter=in_scope), 0),
            nearest_expiry=Min("batches__expiry_date", filter=in_scope & Q(batches__quantity__gt=0)),
        )

        if params.get("category", "").isdigit():
            qs = qs.filter(category_id=int(params["category"]))
        if params.get("is_active") in ("true", "false"):
            qs = qs.filter(is_active=params["is_active"] == "true")
        return qs


MEDICINE_FILTERS = [
    BRANCH_PARAM,
    openapi.Parameter("category", openapi.IN_QUERY, description="Filter by category id", type=openapi.TYPE_INTEGER),
    openapi.Parameter("is_active", openapi.IN_QUERY, description="true / false", type=openapi.TYPE_STRING),
]


class MedicineListCreateView(MedicineQuerysetMixin, generics.ListCreateAPIView):
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "sku", "category__name"]
    ordering_fields = ["name", "price", "created_at"]

    @api_doc(
        operation_id="list_medicines",
        description="List medicines with `quantity` (unexpired units) and `nearest_expiry`, scoped to the caller's branch. Super Admin sees all branches combined unless `branch` is given.",
        tag="Medicines",
        success=MedicineSerializer(many=True),
        errors=(400, 401),
        manual_parameters=MEDICINE_FILTERS,
    )
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)

    @api_doc(
        operation_id="create_medicine",
        description="Add a medicine to the catalogue (Super Admin / Branch Admin). Stock is added separately via inventory batches.",
        tag="Medicines",
        request_body=MedicineSerializer,
        success=MedicineSerializer,
        success_status=201,
        errors=(400, 401, 403),
    )
    def post(self, request, *args, **kwargs):
        return self.create(request, *args, **kwargs)


class MedicineDetailView(MedicineQuerysetMixin, generics.RetrieveUpdateDestroyAPIView):
    @api_doc(operation_id="retrieve_medicine", description="Retrieve a medicine.", tag="Medicines", success=MedicineSerializer, errors=(401, 404), manual_parameters=[BRANCH_PARAM])
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)

    @api_doc(operation_id="update_medicine", description="Replace a medicine (Super Admin / Branch Admin).", tag="Medicines", request_body=MedicineSerializer, success=MedicineSerializer, errors=(400, 401, 403, 404))
    def put(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    @api_doc(operation_id="partial_update_medicine", description="Partially update a medicine, e.g. change price or deactivate (Super Admin / Branch Admin).", tag="Medicines", request_body=MedicineSerializer, success=MedicineSerializer, errors=(400, 401, 403, 404))
    def patch(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    @api_doc(
        operation_id="delete_medicine",
        description="Delete a medicine (Super Admin only). Returns 409 if it has stock or sales history - set `is_active=false` instead.",
        tag="Medicines",
        success="Deleted",
        success_status=204,
        errors=(401, 403, 404, 409),
    )
    def delete(self, request, *args, **kwargs):
        return self.destroy(request, *args, **kwargs)