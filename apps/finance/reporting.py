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


def _amount_bars(items, total):
    """Build bar-chart rows for monetary totals.

    ``tone`` names a palette role rather than a colour so the template decides
    how a bar is painted. Percentages are clamped to 0-100: an over-allocated
    invoice pushes ``collected`` above ``billed``, and an unclamped share would
    render a bar wider than its own track.
    """
    total_val = Decimal(total or 0)
    rows = []
    for label, amount, tone in items:
        percent = round(100 * float(amount / total_val), 1) if total_val > 0 else 0.0
        rows.append(
            {
                "label": label,
                "amount": amount,
                "percent": min(max(percent, 0.0), 100.0),
                "tone": tone,
            }
        )
    return rows


def finance_report(*, as_of=None, residence_id=None, date_from=None, date_to=None):
    """Return financial totals from invoice, payment, and deposit ledgers.

    When provided:
    - ``residence_id`` scopes invoices, deposits, deductions, and payment
      allocations. Student-level ``received`` / ``unapplied`` payment totals
      are only computed unfiltered so split payments are never double-counted
      and unallocated payments are never hidden.
    - ``date_from`` / ``date_to`` filter invoices by ``due_date`` and payments
      by ``paid_on``. Deposit totals remain ledger totals for the residence.
    """
    as_of = as_of or timezone.localdate()
    invoices = invoices_with_totals().filter(
        is_cancelled=False,
        issued_at__isnull=False,
    )
    if residence_id is not None:
        invoices = invoices.filter(
            agreement__booking__accommodation__floor__building__residence_id=residence_id
        )
    if date_from is not None:
        invoices = invoices.filter(due_date__gte=date_from)
    if date_to is not None:
        invoices = invoices.filter(due_date__lte=date_to)

    overdue = invoices.filter(
        issued_at__isnull=False,
        due_date__lt=as_of,
        balance__gt=ZERO,
    )

    invoice_totals = invoices.aggregate(
        invoice_count=Count("pk"),
        billed=Coalesce(Sum("total_amount"), ZERO, output_field=MONEY),
        outstanding=Coalesce(Sum("balance"), ZERO, output_field=MONEY),
    )
    overdue_totals = overdue.aggregate(
        overdue_count=Count("pk"),
        overdue_balance=Coalesce(Sum("balance"), ZERO, output_field=MONEY),
    )
    collected_on_invoices = invoice_totals["billed"] - invoice_totals["outstanding"]
    upcoming_balance = invoice_totals["outstanding"] - overdue_totals["overdue_balance"]
    billing_bars = _amount_bars(
        [
            ("Collected", collected_on_invoices, "gold"),
            ("Current unpaid", upcoming_balance, "neutral"),
            ("Overdue", overdue_totals["overdue_balance"], "danger"),
        ],
        invoice_totals["billed"],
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
    cancelled_payments = Payment.objects.filter(cancelled_at__isnull=False)
    allocations_qs = PaymentAllocation.objects.filter(
        payment__cancelled_at__isnull=True,
        invoice__is_cancelled=False,
    )
    if date_from is not None:
        active_payments = active_payments.filter(paid_on__gte=date_from)
        cancelled_payments = cancelled_payments.filter(paid_on__gte=date_from)
        allocations_qs = allocations_qs.filter(payment__paid_on__gte=date_from)
    if date_to is not None:
        active_payments = active_payments.filter(paid_on__lte=date_to)
        cancelled_payments = cancelled_payments.filter(paid_on__lte=date_to)
        allocations_qs = allocations_qs.filter(payment__paid_on__lte=date_to)

    if residence_id is not None:
        # Payments are student-level; only PaymentAllocation rows can be
        # attributed accurately to a residence. Never sum whole Payment.amount
        # across residences, because split payments would double-count and
        # wholly unallocated payments would disappear silently.
        allocations_qs = allocations_qs.filter(
            invoice__agreement__booking__accommodation__floor__building__residence_id=residence_id
        )
        allocated = allocations_qs.aggregate(
            total=Coalesce(Sum("amount"), ZERO, output_field=MONEY)
        )["total"]
        active_payments = active_payments.filter(
            allocations__invoice__agreement__booking__accommodation__floor__building__residence_id=residence_id
        ).distinct()
        payments_received = {
            "residence_filtered": True,
            "payment_count": active_payments.count(),
            "received": None,
            "allocated": allocated,
            "unapplied": None,
            "cancelled_count": None,
        }
        payment_bars = []
    else:
        payments_received = active_payments.aggregate(
            payment_count=Count("pk"),
            received=Coalesce(Sum("amount"), ZERO, output_field=MONEY),
        )
        allocated = allocations_qs.aggregate(
            total=Coalesce(Sum("amount"), ZERO, output_field=MONEY)
        )["total"]
        payments_received["residence_filtered"] = False
        payments_received["allocated"] = allocated
        payments_received["unapplied"] = payments_received["received"] - allocated
        payments_received["cancelled_count"] = cancelled_payments.count()
        payment_bars = _amount_bars(
            [
                ("Allocated", payments_received["allocated"], "gold"),
                (
                    "Unapplied cash",
                    max(payments_received["unapplied"], Decimal("0.00")),
                    "neutral",
                ),
            ],
            payments_received["received"],
        )

    deposits = Deposit.objects.all()
    deductions = DepositDeduction.objects.all()
    if residence_id is not None:
        deposits = deposits.filter(
            booking__accommodation__floor__building__residence_id=residence_id
        )
        deductions = deductions.filter(deposit__in=deposits)

    deposit_totals = deposits.aggregate(
        deposit_count=Count("pk"),
        required=Coalesce(Sum("amount_required"), ZERO, output_field=MONEY),
        received=Coalesce(Sum("amount_received"), ZERO, output_field=MONEY),
        refunded=Coalesce(Sum("amount_refunded"), ZERO, output_field=MONEY),
        awaiting_count=Count("pk", filter=Q(amount_received__isnull=True)),
        held_count=Count(
            "pk",
            filter=Q(amount_received__isnull=False, amount_refunded__isnull=True),
        ),
        refunded_count=Count("pk", filter=Q(amount_refunded__isnull=False)),
    )
    deposit_totals["deducted"] = deductions.aggregate(
        total=Coalesce(Sum("amount"), ZERO, output_field=MONEY)
    )["total"]
    deposit_totals["held"] = (
        deposit_totals["received"]
        - deposit_totals["deducted"]
        - deposit_totals["refunded"]
    )
    deposit_totals["awaiting_amount"] = deposits.filter(
        amount_received__isnull=True
    ).aggregate(total=Coalesce(Sum("amount_required"), ZERO, output_field=MONEY))["total"]

    return {
        "as_of": as_of,
        "invoices": {**invoice_totals, **overdue_totals},
        "billing_bars": billing_bars,
        "overdue_invoices": overdue.select_related(
            "agreement__booking__student__user", "agreement__booking__accommodation"
        ).order_by("due_date", "pk")[:10],
        "student_balances": student_balances,
        "payments": payments_received,
        "payment_bars": payment_bars,
        "recent_payments": active_payments.select_related("student__user")
        .order_by("-paid_on", "-pk")[:10],
        "deposits": deposit_totals,
    }
