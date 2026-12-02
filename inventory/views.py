from drf_yasg import openapi
from rest_framework import filters, generics, status
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from utils.mixins import BranchScopedMixin
from utils.permissions import IsAdminRole
from utils.swagger import BRANCH_PARAM, api_doc

from .models import StockBatch, StockMovement
from .serializers import StockAdjustSerializer, StockBatchSerializer, StockMovementSerializer, StockReceiveSerializer
from .services import adjust_stock, receive_stock

BATCH_TAG = "Inventory"
MOVEMENT_TAG = "Stock Movements"


class StockBatchBase(BranchScopedMixin):
    queryset = StockBatch.objects.select_related("branch", "medicine")
    serializer_class = StockBatchSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return qs
        medicine = self.request.query_params.get("medicine", "")
        return qs.filter(medicine_id=int(medicine)) if medicine.isdigit() else qs

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method in SAFE_METHODS else [IsAdminRole()]


class StockBatchListCreateView(StockBatchBase, generics.ListCreateAPIView):
    """Per-branch inventory. Read: all roles (own branch). Receive stock: Super Admin / Branch Admin."""

    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["batch_number", "medicine__name", "medicine__sku"]
    ordering_fields = ["expiry_date", "quantity"]

    @api_doc(
        operation_id="list_stock_batches",
        description="List stock batches of the caller's branch (Super Admin: all, or one via `branch`).",
        tag=BATCH_TAG,
        success=StockBatchSerializer(many=True),
        errors=(400, 401),
        manual_parameters=[BRANCH_PARAM, openapi.Parameter("medicine", openapi.IN_QUERY, description="Filter by medicine id", type=openapi.TYPE_INTEGER)],
    )
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)

    @api_doc(
        operation_id="receive_stock",
        description="Receive stock into a branch. Creates the batch (or adds to an existing batch with the same number and expiry) "
        "and writes a RECEIPT stock movement. `branch` is mandatory for Super Admin and forbidden to differ from own branch for Branch Admin.",
        tag=BATCH_TAG,
        request_body=StockReceiveSerializer,
        success=StockBatchSerializer,
        success_status=201,
        errors=(400, 401, 403),
    )
    def post(self, request, *args, **kwargs):
        serializer = StockReceiveSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        batch = receive_stock(user=request.user, **serializer.validated_data)
        return Response(StockBatchSerializer(batch).data, status=status.HTTP_201_CREATED)


class StockBatchDetailView(StockBatchBase, generics.RetrieveAPIView):
    @api_doc(operation_id="retrieve_stock_batch", description="Retrieve a stock batch of the caller's branch.", tag=BATCH_TAG, success=StockBatchSerializer, errors=(401, 404))
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)


class StockBatchAdjustView(StockBatchBase, generics.GenericAPIView):
    """Signed manual correction of a batch (damage, recount...). Never allowed to go below zero."""

    @api_doc(
        operation_id="adjust_stock_batch",
        description="Add (positive) or remove (negative) units from a batch with a mandatory reason. "
        "Writes an ADJUSTMENT stock movement. Returns 409 if the result would be negative.",
        tag=BATCH_TAG,
        request_body=StockAdjustSerializer,
        success=StockBatchSerializer,
        errors=(400, 401, 403, 404, 409),
    )
    def post(self, request, *args, **kwargs):
        batch = self.get_object()  # branch-scoped: other branches' batches 404
        serializer = StockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        batch = adjust_stock(user=request.user, batch_id=batch.pk, **serializer.validated_data)
        return Response(StockBatchSerializer(batch).data)


class StockMovementBase(BranchScopedMixin):
    queryset = StockMovement.objects.select_related("medicine", "batch", "created_by")
    serializer_class = StockMovementSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return qs
        params = self.request.query_params
        if params.get("medicine", "").isdigit():
            qs = qs.filter(medicine_id=int(params["medicine"]))
        if params.get("type") in StockMovement.Type.values:
            qs = qs.filter(movement_type=params["type"])
        return qs


class StockMovementListView(StockMovementBase, generics.ListAPIView):
    filter_backends = [filters.SearchFilter]
    search_fields = ["reference", "medicine__name"]

    @api_doc(
        operation_id="list_stock_movements",
        description="Read-only audit trail of stock changes (RECEIPT, SALE, ADJUSTMENT) for the caller's branch.",
        tag=MOVEMENT_TAG,
        success=StockMovementSerializer(many=True),
        errors=(400, 401),
        manual_parameters=[
            BRANCH_PARAM,
            openapi.Parameter("medicine", openapi.IN_QUERY, description="Filter by medicine id", type=openapi.TYPE_INTEGER),
            openapi.Parameter("type", openapi.IN_QUERY, description="RECEIPT, SALE or ADJUSTMENT", type=openapi.TYPE_STRING),
        ],
    )
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)


class StockMovementDetailView(StockMovementBase, generics.RetrieveAPIView):
    @api_doc(operation_id="retrieve_stock_movement", description="Retrieve one stock movement.", tag=MOVEMENT_TAG, success=StockMovementSerializer, errors=(401, 404))
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)