"""Read-only finance summaries for staff reports."""

from decimal import Decimal

from django.db.models import (
    Case,
    Count,
    DecimalField,
    F,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Deposit, DepositDeduction, Invoice, InvoiceLine, Payment, PaymentAllocation


MONEY = DecimalField(max_digits=12, decimal_places=2)
ZERO = Value(Decimal("0.00"), output_field=MONEY)


def _sum_subquery(queryset, group_field):
    return Coalesce(
        Subquery(
            queryset.order_by()
            .values(group_field)
            .annotate(total=Sum("amount"))
            .values("total")[:1],
            output_field=MONEY,
        ),
        ZERO,
        output_field=MONEY,
    )


def invoices_with_totals():
    """Annotate invoices with line total, live allocations, and balance."""
    lines = InvoiceLine.objects.filter(invoice_id=OuterRef("pk"))
    allocations = PaymentAllocation.objects.filter(
        invoice_id=OuterRef("pk"), payment__cancelled_at__isnull=True
    )
    return Invoice.objects.annotate(
        total_amount=_sum_subquery(lines, "invoice_id"),
        allocated_amount=_sum_subquery(allocations, "invoice_id"),
    ).annotate(
        balance=Case(
            When(is_cancelled=True, then=ZERO),
            default=F("total_amount") - F("allocated_amount"),
            output_field=MONEY,
        )
    )


def finance_report(*, as_of=None):
    """Return financial totals from invoice, payment, and deposit ledgers."""
    as_of = as_of or timezone.localdate()
    invoices = invoices_with_totals().filter(is_cancelled=False)
    overdue = invoices.filter(due_date__lt=as_of, balance__gt=ZERO)

    invoice_totals = invoices.aggregate(
        invoice_count=Count("pk"),
        billed=Coalesce(Sum("total_amount"), ZERO, output_field=MONEY),
        outstanding=Coalesce(Sum("balance"), ZERO, output_field=MONEY),
    )
    overdue_totals = overdue.aggregate(
        overdue_count=Count("pk"),
        overdue_balance=Coalesce(Sum("balance"), ZERO, output_field=MONEY),
    )
    student_balances = (
        invoices.values(
            "agreement__booking__student_id",
            "agreement__booking__student__user__first_name",
            "agreement__booking__student__user__last_name",
            "agreement__booking__student__user__email",
        )
        .annotate(balance=Sum("balance"))
        .filter(balance__gt=Decimal("0.00"))
        .order_by("-balance")[:10]
    )

    active_payments = Payment.objects.filter(cancelled_at__isnull=True)
    payments_received = active_payments.aggregate(
        payment_count=Count("pk"),
        received=Coalesce(Sum("amount"), ZERO, output_field=MONEY),
    )
    allocated = PaymentAllocation.objects.filter(
        payment__cancelled_at__isnull=True,
        invoice__is_cancelled=False,
    ).aggregate(total=Coalesce(Sum("amount"), ZERO, output_field=MONEY))["total"]
    payments_received["allocated"] = allocated
    payments_received["unapplied"] = payments_received["received"] - allocated
    payments_received["cancelled_count"] = Payment.objects.filter(
        cancelled_at__isnull=False
    ).count()

    deductions = DepositDeduction.objects.filter(deposit_id=OuterRef("pk"))
    deposits = Deposit.objects.annotate(
        deducted=_sum_subquery(deductions, "deposit_id")
    ).annotate(
        held=Coalesce(F("amount_received"), ZERO, output_field=MONEY)
        - F("deducted")
        - Coalesce(F("amount_refunded"), ZERO, output_field=MONEY)
    )
    deposit_totals = deposits.aggregate(
        deposit_count=Count("pk"),
        required=Coalesce(Sum("amount_required"), ZERO, output_field=MONEY),
        received=Coalesce(Sum("amount_received"), ZERO, output_field=MONEY),
        deducted=Coalesce(Sum("deducted"), ZERO, output_field=MONEY),
        refunded=Coalesce(Sum("amount_refunded"), ZERO, output_field=MONEY),
        held=Coalesce(Sum("held"), ZERO, output_field=MONEY),
        awaiting_count=Count("pk", filter=Q(amount_received__isnull=True)),
        held_count=Count(
            "pk",
            filter=Q(amount_received__isnull=False, amount_refunded__isnull=True),
        ),
        refunded_count=Count("pk", filter=Q(amount_refunded__isnull=False)),
    )
    deposit_totals["awaiting_amount"] = deposits.filter(
        amount_received__isnull=True
    ).aggregate(total=Coalesce(Sum("amount_required"), ZERO, output_field=MONEY))["total"]

    return {
        "as_of": as_of,
        "invoices": {**invoice_totals, **overdue_totals},
        "overdue_invoices": overdue.select_related(
            "agreement__booking__student__user", "agreement__booking__accommodation"
        ).order_by("due_date", "pk")[:10],
        "student_balances": student_balances,
        "payments": payments_received,
        "recent_payments": active_payments.select_related("student__user")
        .order_by("-paid_on", "-pk")[:10],
        "deposits": deposit_totals,
    }
