from django.urls import path

from . import report_views, views


app_name = "students"

urlpatterns = [
        path(
        "staff/guarantor-checks/<int:pk>/review/",
        views.staff_review_guarantor,
        name="staff_review_guarantor",
    ),
    path(
        "staff/reports/applications/",
        report_views.application_report,
        name="application_report",
    ),
    path(
        "applications/status/",
        report_views.my_application_status,
        name="my_application_status",
    ),

    path("signup/", views.signup, name="signup"),
    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("guarantors/", views.guarantor_list, name="guarantor_list"),
    path("guarantors/add/", views.guarantor_create, name="guarantor_create"),
    path("guarantors/<int:pk>/edit/", views.guarantor_edit, name="guarantor_edit"),
    path("guarantors/<int:pk>/delete/", views.guarantor_delete, name="guarantor_delete"),
    path("directory/", views.student_list, name="student_list"),
    path("applications/", views.application_list, name="application_list"),
    path("applications/new/", views.application_create, name="application_create"),
    path(
        "applications/<int:pk>/",
        views.application_detail,
        name="application_detail",
    ),
    path(
        "applications/<int:pk>/edit/",
        views.application_edit,
        name="application_edit",
    ),
    path(
        "applications/<int:pk>/choices/add/",
        views.application_add_choice,
        name="application_add_choice",
    ),
    path(
        "applications/<int:pk>/choices/<int:choice_pk>/remove/",
        views.application_remove_choice,
        name="application_remove_choice",
    ),
    path(
        "applications/<int:pk>/guarantors/attach/",
        views.application_attach_guarantor,
        name="application_attach_guarantor",
    ),
    path(
        "applications/<int:pk>/documents/upload/",
        views.application_upload_document,
        name="application_upload_document",
    ),
    path(
        "applications/<int:pk>/submit/",
        views.application_submit,
        name="application_submit",
    ),
    path(
        "applications/<int:pk>/withdraw/",
        views.application_withdraw,
        name="application_withdraw",
    ),
    path(
        "staff/applications/",
        views.staff_application_list,
        name="staff_application_list",
    ),
    path(
        "staff/applications/<int:pk>/",
        views.staff_application_detail,
        name="staff_application_detail",
    ),
    path(
        "staff/documents/<int:pk>/review/",
        views.staff_review_document,
        name="staff_review_document",
    ),
    path(
        "staff/guarantor-checks/<int:pk>/review/",
        views.staff_review_guarantor,
        name="staff_review_guarantor",
    ),
]
