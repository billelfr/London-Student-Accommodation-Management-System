from django.urls import path

from . import views


app_name = "finance"

urlpatterns = [
    path("reports/", views.report, name="report"),
    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/export/csv/", views.invoice_export_csv, name="invoice_export_csv"),
    path("invoices/new/", views.invoice_create, name="invoice_create"),
    path("invoices/generate/", views.invoice_generate, name="invoice_generate"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/pdf/", views.invoice_pdf, name="invoice_pdf"),
    path("invoices/<int:pk>/edit/", views.invoice_edit, name="invoice_edit"),
    path("invoices/<int:pk>/lines/add/", views.invoice_add_line, name="invoice_add_line"),
    path(
        "invoices/<int:pk>/lines/<int:line_pk>/remove/",
        views.invoice_remove_line,
        name="invoice_remove_line",
    ),
    path("invoices/<int:pk>/issue/", views.invoice_issue, name="invoice_issue"),
    path("invoices/<int:pk>/cancel/", views.invoice_cancel, name="invoice_cancel"),
    path("payments/", views.payment_list, name="payment_list"),
    path("payments/export/csv/", views.payment_export_csv, name="payment_export_csv"),
    path("payments/new/", views.payment_create, name="payment_create"),
    path("payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path("payments/<int:pk>/pdf/", views.payment_receipt_pdf, name="payment_receipt_pdf"),
    path("payments/<int:pk>/allocate/", views.payment_allocate, name="payment_allocate"),
    path("payments/<int:pk>/cancel/", views.payment_cancel, name="payment_cancel"),
    path("deposits/", views.deposit_list, name="deposit_list"),
    path("deposits/new/", views.deposit_create, name="deposit_create"),
    path("deposits/<int:pk>/", views.deposit_detail, name="deposit_detail"),
    path("deposits/<int:pk>/edit/", views.deposit_edit, name="deposit_edit"),
    path("deposits/<int:pk>/receive/", views.deposit_receive, name="deposit_receive"),
    path("deposits/<int:pk>/refund/", views.deposit_refund, name="deposit_refund"),
    path(
        "deposits/<int:pk>/deductions/add/",
        views.deposit_add_deduction,
        name="deposit_add_deduction",
    ),
    path("my/invoices/", views.my_invoices, name="my_invoices"),
    path("my/payments/", views.my_payments, name="my_payments"),
]
