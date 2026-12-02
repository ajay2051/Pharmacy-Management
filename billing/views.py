from rest_framework import filters, generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from utils.mixins import BranchScopedMixin
from utils.resolve_branch import resolve_branch_for_write
from utils.swagger import BRANCH_PARAM, IDEMPOTENCY_HEADER, api_doc

from .models import Invoice
from .serializers import InvoiceCreateSerializer, InvoiceSerializer
from .services import create_invoice

TAG = "Billing"


class InvoiceBase(BranchScopedMixin):
    """Invoices are immutable: only list / create / retrieve exist."""

    queryset = Invoice.objects.select_related("branch", "created_by").prefetch_related("items__medicine", "items__batch")
    serializer_class = InvoiceSerializer


class InvoiceListCreateView(InvoiceBase, generics.ListCreateAPIView):
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["invoice_number", "customer_name"]
    ordering_fields = ["created_at", "total"]

    @api_doc(
        operation_id="list_invoices",
        description="List invoices of the caller's branch (Super Admin: all, or one via `branch`).",
        tag=TAG,
        success=InvoiceSerializer(many=True),
        errors=(400, 401),
        manual_parameters=[BRANCH_PARAM],
    )
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)

    @api_doc(
        operation_id="create_invoice",
        description="Create a sales invoice with one or more medicines and deduct stock atomically "
        "(earliest-expiry batches first, expired batches never sold). Returns 409 with per-medicine shortages when stock is insufficient, "
        "leaving no partial data. Replaying the same `Idempotency-Key` returns the original invoice (200) without deducting again.",
        tag=TAG,
        request_body=InvoiceCreateSerializer,
        success=InvoiceSerializer,
        success_status=201,
        errors=(400, 401, 403, 409),
        extra_responses={200: InvoiceSerializer},
        manual_parameters=[IDEMPOTENCY_HEADER],
    )
    def post(self, request, *args, **kwargs):
        serializer = InvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        key = request.headers.get("Idempotency-Key") or data.get("idempotency_key") or None
        if key and len(key) > 100:
            raise ValidationError({"idempotency_key": "Must be at most 100 characters."})

        branch = resolve_branch_for_write(request.user, data.get("branch"))
        invoice, created = create_invoice(
            user=request.user,
            branch=branch,
            items=data["items"],
            customer_name=data["customer_name"],
            discount=data["discount"],
            idempotency_key=key,
        )
        invoice = self.get_queryset().get(pk=invoice.pk)
        return Response(InvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class InvoiceDetailView(InvoiceBase, generics.RetrieveAPIView):
    @api_doc(operation_id="retrieve_invoice", description="Retrieve an invoice with its line items.", tag=TAG, success=InvoiceSerializer, errors=(401, 404))
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)