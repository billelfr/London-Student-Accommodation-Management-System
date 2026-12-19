from django.urls import path

from . import views


app_name = "properties"

urlpatterns = [
    path("residences/", views.residence_list, name="residence_list"),
    path("residences/add/", views.residence_create, name="residence_create"),
    path("residences/<int:pk>/edit/", views.residence_edit, name="residence_edit"),
    path("accommodations/", views.accommodation_list, name="accommodation_list"),
    path("accommodations/add/", views.accommodation_create, name="accommodation_create"),
    path("accommodations/<int:pk>/", views.accommodation_detail, name="accommodation_detail"),
    path("accommodations/<int:pk>/edit/", views.accommodation_edit, name="accommodation_edit"),
    path(
        "accommodations/<int:pk>/status/",
        views.accommodation_change_status,
        name="accommodation_change_status",
    ),
    path("rates/", views.rate_list, name="rate_list"),
    path("rates/add/", views.rate_create, name="rate_create"),
    path("unavailabilities/add/", views.unavailability_create, name="unavailability_create"),
    path("facilities/bookings/", views.facility_booking_list, name="facility_booking_list"),
    path("facilities/bookings/add/", views.facility_booking_create, name="facility_booking_create"),
    path(
        "facilities/bookings/<int:pk>/cancel/",
        views.facility_booking_cancel,
        name="facility_booking_cancel",
    ),
]
