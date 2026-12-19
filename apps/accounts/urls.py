from django.contrib.auth import views as auth_views
from django.urls import path

from .views import (
    EmailLoginView,
    account_create,
    account_detail,
    account_list,
    account_toggle_active,
    account_update,
    home,
    role_create,
    role_list,
    role_update,
)


urlpatterns = [
    path("", home, name="home"),
    path(
        "login/",
        EmailLoginView.as_view(),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(next_page="home"), name="logout"),
    path("users/", account_list, name="account_list"),
    path("users/add/", account_create, name="account_create"),
    path("users/<int:pk>/", account_detail, name="account_detail"),
    path("users/<int:pk>/edit/", account_update, name="account_update"),
    path("users/<int:pk>/toggle-active/", account_toggle_active, name="account_toggle_active"),
    path("roles/", role_list, name="role_list"),
    path("roles/add/", role_create, name="role_create"),
    path("roles/<int:pk>/edit/", role_update, name="role_update"),

    # Short aliases for account administration naming used by callers.
    path("accounts/", account_list, name="user_list"),
    path("accounts/add/", account_create, name="user_create"),
    path("accounts/<int:pk>/", account_detail, name="user_detail"),
    path("accounts/<int:pk>/edit/", account_update, name="user_edit"),
]
