from django.contrib import admin

from .models import (
    Deposit,
    DepositDeduction,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
)


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 1


class PaymentAllocationInline(admin.TabularInline):
    model = PaymentAllocation
    extra = 1
    autocomplete_fields = ("invoice",)


class DepositDeductionInline(admin.TabularInline):
    model = DepositDeduction
    extra = 1


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "agreement",
        "period_start",
        "period_end",
        "due_date",
        "issued_at",
        "is_cancelled",
    )
    list_filter = ("is_cancelled", "due_date")
    search_fields = (
        "invoice_number",
        "agreement__booking__student__user__email",
    )
    date_hierarchy = "due_date"
    inlines = (InvoiceLineInline,)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "receipt_number",
        "student",
        "paid_on",
        "amount",
        "method",
        "cancelled_at",
    )
    list_filter = ("method", "paid_on")
    search_fields = (
        "receipt_number",
        "reference",
        "student__user__email",
    )
    date_hierarchy = "paid_on"
    inlines = (PaymentAllocationInline,)


@admin.register(Deposit)
class DepositAdmin(admin.ModelAdmin):
    list_display = (
        "booking",
        "amount_required",
        "amount_received",
        "received_on",
        "amount_refunded",
        "refunded_on",
    )
    list_filter = ("received_on", "refunded_on")
    search_fields = ("booking__student__user__email", "booking__accommodation__code")
    inlines = (DepositDeductionInline,)
