from django.urls import path

from . import views


app_name = "bookings"

urlpatterns = [
    path("mine/", views.my_bookings, name="my_bookings"),
    path("<int:pk>/", views.booking_detail, name="booking_detail"),
    path("<int:pk>/accept/", views.offer_accept, name="offer_accept"),
    path("<int:pk>/decline/", views.offer_decline, name="offer_decline"),
    path("<int:pk>/cancel/", views.booking_cancel, name="booking_cancel"),
    path("staff/", views.booking_list, name="booking_list"),
    path(
        "staff/applications/<int:application_pk>/offer/",
        views.offer_create,
        name="offer_create",
    ),
    path(
        "staff/<int:pk>/cancel/",
        views.staff_booking_cancel,
        name="staff_booking_cancel",
    ),
]
