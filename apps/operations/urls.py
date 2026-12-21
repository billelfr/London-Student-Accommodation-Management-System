from django.urls import path

from . import views


app_name = "operations"

urlpatterns = [
    path("reports/", views.report, name="report"),
    path("maintenance/", views.request_list, name="request_list"),
    path("maintenance/<int:pk>/", views.request_detail, name="request_detail"),
    path("maintenance/<int:pk>/triage/", views.request_triage, name="request_triage"),
    path(
        "maintenance/<int:pk>/work-orders/add/",
        views.work_order_create,
        name="work_order_create",
    ),
    path(
        "maintenance/<int:pk>/work-orders/<int:work_order_pk>/edit/",
        views.work_order_edit,
        name="work_order_edit",
    ),
    path("complaints/", views.complaint_list, name="complaint_list"),
    path("complaints/<int:pk>/", views.complaint_detail, name="complaint_detail"),
    path("my/requests/", views.my_requests, name="my_requests"),
    path("my/requests/new/", views.request_create, name="request_create"),
    path("my/requests/<int:pk>/", views.my_request_detail, name="my_request_detail"),
    path("my/complaints/", views.my_complaints, name="my_complaints"),
    path("my/complaints/new/", views.complaint_create, name="complaint_create"),
]
