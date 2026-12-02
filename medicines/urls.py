from django.urls import path

from .views import CategoryDetailView, CategoryListCreateView, MedicineDetailView, MedicineListCreateView

urlpatterns = [
    path("categories/", CategoryListCreateView.as_view(), name="category-list"),
    path("categories/<int:pk>/", CategoryDetailView.as_view(), name="category-detail"),
    path("medicines/", MedicineListCreateView.as_view(), name="medicine-list"),
    path("medicines/<int:pk>/", MedicineDetailView.as_view(), name="medicine-detail"),
]