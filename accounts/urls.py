from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.create_user_views import CreateUserView
from accounts.login_views import UserLoginView

urlpatterns = [
    path('login/', UserLoginView.as_view(), name='login'),
    path('create_users/', CreateUserView.as_view(), name='create_users'),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
]
