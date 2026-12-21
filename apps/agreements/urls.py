from django.urls import path

from . import views


app_name = "agreements"

urlpatterns = [
    path("", views.agreement_list, name="list"),
    path("bookings/<int:booking_pk>/", views.booking_agreements, name="booking_agreements"),
    path("bookings/<int:booking_pk>/new/", views.agreement_create, name="create"),
    path(
        "bookings/<int:booking_pk>/inspections/<str:kind>/new/",
        views.inspection_create,
        name="inspection_create",
    ),
    path("<int:pk>/", views.agreement_detail, name="detail"),
    path("<int:pk>/send/", views.agreement_send, name="send"),
    path("<int:pk>/accept/", views.agreement_accept, name="accept"),
    path("<int:pk>/cancel/", views.agreement_cancel, name="cancel"),
    path(
        "<int:pk>/right-to-rent/new/",
        views.right_to_rent_create,
        name="right_to_rent_create",
    ),
]
