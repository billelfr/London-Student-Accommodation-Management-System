from django.urls import path

from .views import (
    account_create,
    account_detail,
    account_list,
    account_toggle_active,
    account_update,
    role_create,
    role_list,
    role_update,
)


app_name = "accounts"

urlpatterns = [
    path("", account_list, name="account_list"),
    path("add/", account_create, name="account_create"),
    path("<int:pk>/", account_detail, name="account_detail"),
    path("<int:pk>/edit/", account_update, name="account_update"),
    path("<int:pk>/toggle-active/", account_toggle_active, name="account_toggle_active"),
    path("roles/", role_list, name="role_list"),
    path("roles/add/", role_create, name="role_create"),
    path("roles/<int:pk>/edit/", role_update, name="role_update"),
]
