from django.urls import path

from .views import StockBatchAdjustView, StockBatchDetailView, StockBatchListCreateView, StockMovementDetailView, StockMovementListView

urlpatterns = [
    path("batches/", StockBatchListCreateView.as_view(), name="stockbatch-list"),
    path("batches/<int:pk>/", StockBatchDetailView.as_view(), name="stockbatch-detail"),
    path("batches/<int:pk>/adjust/", StockBatchAdjustView.as_view(), name="stockbatch-adjust"),
    path("movements/", StockMovementListView.as_view(), name="stockmovement-list"),
    path("movements/<int:pk>/", StockMovementDetailView.as_view(), name="stockmovement-detail"),
]