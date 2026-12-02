"""
URL configuration for project project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

schema_view = get_schema_view(
    openapi.Info(
        title="Mini Pharmacy API",
        default_version="v1",
        description="API for Mini Pharmacy Application",
        terms_of_service="http://127.0.0.1:8000/",
        contact=openapi.Contact(email="contact@snippets.local"),
        license=openapi.License(name="BSD License"),
    ),
    public=True,
    permission_classes=[
        permissions.AllowAny,
    ],
)


class Home(APIView):
    def get(self, request):
        return Response({"message": "Welcome to Mini Pharmacy API..."})


urlpatterns = [
    path('admin/', admin.site.urls),
    path("", Home.as_view(), name="home"),

    path(
        "api/v1/docs/",
        schema_view.with_ui("swagger", cache_timeout=0),
        name="schema-swagger-ui",
    ),
    path('api/v1/auth/', include('accounts.urls'), name='auth'),
    path('api/v1/', include('branches.urls'), name='branches'),
    path('api/v1/', include('inventory.urls'), name='inventory'),
    path('api/v1/', include('medicines.urls'), name='medicines'),
    path('api/v1/', include('billing.urls'), name='billing'),

    path("__debug__/", include("debug_toolbar.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
