from django.contrib import admin
from django.urls import include, path


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.accounts.urls")),
    path(
        "accounts/",
        include(("apps.accounts.account_urls", "accounts"), namespace="accounts"),
    ),
    path("properties/", include("apps.properties.urls")),
    path("students/", include("apps.students.urls")),
    path("bookings/", include("apps.bookings.urls")),
    path("agreements/", include("apps.agreements.urls")),
    path("finance/", include("apps.finance.urls")),
    path("operations/", include("apps.operations.urls")),
]
