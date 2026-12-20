"""Finance business rules (task P3-04).

Implements the contract agreed in docs/conventions.md:

    generate_invoices(agreement, *, through_date) -> list[Invoice]
    allocate_payment(payment, invoice_amounts, *, actor) -> list[PaymentAllocation]
    outstanding_balance(student_or_agreement) -> Decimal

plus the deposit ledger operations the same section describes.

Rules decided here, all testable and all documented in
docs/schema-finance-operations.md:

* Billing periods tile the half-open stay interval ``[start_date, end_date)``,
  matching the availability contract. A final short period is pro-rated by days.
* Rent is due at the start of the period it covers.
* The idempotency key is ``(agreement, period_start, period_end)`` over live
  invoices (finding F-07), enforced by a database constraint as well as here.
* A cancelled payment does not reduce a balance, and a cancelled invoice is not
  owed (finding F-05).
* Nothing is deleted. Cancellations and refunds are recorded as further events.

Every function that writes more than one row is atomic, and takes row locks
before it reads the figures it validates against, so two concurrent allocations
cannot both pass the same check.
"""

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.services import log_action
from apps.agreements.models import Agreement, BillingUnit

from .models import Deposit, DepositDeduction, Invoice, InvoiceLine, Payment, PaymentAllocation


ZERO = Decimal("0.00")
PENNY = Decimal("0.01")


def reference_number(prefix):
    """Human-readable, collision-resistant document number."""
    return f"{prefix}-{timezone.now():%Y%m%d}-{uuid4().hex[:6].upper()}"


def money(value):
    """Round a computed amount to the stored scale of numeric(10, 2).

    Explicit because the database quantizes silently: a value with more than two
    decimal places reaches PostgreSQL and is rounded without complaint, so every
    computed figure is rounded here where the rule is visible.
    """
    return Decimal(value).quantize(PENNY, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------------------- #
# Billing schedule
# --------------------------------------------------------------------------- #


def _add_months(value, months):
    index = value.month - 1 + months
    year = value.year + index // 12
    month = index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _advance(value, unit):
    if unit == BillingUnit.WEEK:
        return value + timedelta(days=7)
    if unit == BillingUnit.MONTH:
        return _add_months(value, 1)
    raise ValidationError(f"Unsupported billing unit: {unit!r}")


def billing_periods(agreement, *, through_date):
    """Yield ``(period_start, period_end, amount)`` for one agreement.

    ``period_end`` is inclusive, as stored on the invoice. The stay itself is
    half-open, so the last period ends the day before the booking ends. A period
    shorter than a whole billing unit is charged pro rata by days.
    """
    booking = agreement.booking
    stay_end = booking.end_date
    rate = agreement.rent_amount
    unit = agreement.billing_unit

    period_start = booking.start_date
    while period_start < stay_end and period_start <= through_date:
        full_end = _advance(period_start, unit)
        period_end_exclusive = min(full_end, stay_end)

        full_days = (full_end - period_start).days
        actual_days = (period_end_exclusive - period_start).days
        if actual_days == full_days:
            amount = money(rate)
        else:
            amount = money(rate * Decimal(actual_days) / Decimal(full_days))

        yield period_start, period_end_exclusive - timedelta(days=1), amount
        period_start = full_end


@transaction.atomic
def generate_invoices(agreement, *, through_date, actor=None):
    """Create any missing invoices for the agreement up to ``through_date``.

    Returns only the invoices created by this call, so a repeat call returns an
    empty list. Periods already covered by a live invoice are skipped; a period
    whose invoice was cancelled is regenerated.
    """
    # Lock the agreement, not the invoices. On a first run there are no invoice
    # rows to lock, so two concurrent calls would both read an empty `covered`
    # set and one would hit the uniqueness constraint instead of being
    # idempotent. Locking the parent serialises generation per agreement.
    Agreement.objects.select_for_update().get(pk=agreement.pk)

    covered = set(
        Invoice.objects.filter(
            agreement=agreement, is_cancelled=False
        ).values_list("period_start", "period_end")
    )

    created = []
    for period_start, period_end, amount in billing_periods(
        agreement, through_date=through_date
    ):
        if (period_start, period_end) in covered:
            continue

        invoice = Invoice.objects.create(
            agreement=agreement,
            invoice_number=reference_number("INV"),
            period_start=period_start,
            period_end=period_end,
            due_date=period_start,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            label=f"Rent {period_start} to {period_end}",
            amount=amount,
        )
        created.append(invoice)

    if created:
        log_action(
            actor,
            "invoices_generated",
            agreement,
            details={
                "actor": "system" if actor is None else "user",
                "invoice_ids": [invoice.pk for invoice in created],
            },
        )
    return created


# --------------------------------------------------------------------------- #
# Balances
# --------------------------------------------------------------------------- #


def invoice_total(invoice):
    return money(invoice.lines.aggregate(total=Sum("amount"))["total"] or ZERO)


def invoice_allocated(invoice):
    """Allocations from live payments only; a cancelled payment pays nothing."""
    total = invoice.payment_allocations.filter(
        payment__cancelled_at__isnull=True
    ).aggregate(total=Sum("amount"))["total"]
    return money(total or ZERO)


def invoice_outstanding(invoice):
    if invoice.is_cancelled:
        return ZERO
    return invoice_total(invoice) - invoice_allocated(invoice)


def payment_unapplied(payment):
    """How much of a payment is still free to allocate.

    An allocation against a cancelled invoice is released: the invoice is no
    longer owed, so the money it absorbed becomes available again and can be
    applied elsewhere. The allocation row itself is kept, so the history still
    shows where the money went before the invoice was cancelled.
    """
    allocated = payment.allocations.filter(invoice__is_cancelled=False).aggregate(
        total=Sum("amount")
    )["total"] or ZERO
    return money(payment.amount - allocated)


def outstanding_balance(student_or_agreement):
    """What a student, or one agreement, still owes.

    Cancelled invoices are not owed and cancelled payments do not pay, so a
    reversal restores the balance it previously reduced without deleting
    anything.
    """
    if isinstance(student_or_agreement, Agreement):
        invoices = Invoice.objects.filter(agreement=student_or_agreement)
    else:
        invoices = Invoice.objects.filter(
            agreement__booking__student=student_or_agreement
        )
    invoices = invoices.filter(is_cancelled=False)

    billed = InvoiceLine.objects.filter(invoice__in=invoices).aggregate(
        total=Sum("amount")
    )["total"] or ZERO
    paid = PaymentAllocation.objects.filter(
        invoice__in=invoices, payment__cancelled_at__isnull=True
    ).aggregate(total=Sum("amount"))["total"] or ZERO

    return money(billed - paid)


# --------------------------------------------------------------------------- #
# Payments
# --------------------------------------------------------------------------- #


def _as_items(invoice_amounts):
    if hasattr(invoice_amounts, "items"):
        return list(invoice_amounts.items())
    return list(invoice_amounts)


@transaction.atomic
def allocate_payment(payment, invoice_amounts, *, actor):
    """Apply one payment across one or more invoices, all or nothing.

    ``invoice_amounts`` maps Invoice to Decimal, or is an iterable of pairs.
    Raises ValidationError and writes nothing if any part of the request is
    invalid, so a partially applied payment is not a reachable state.
    """
    items = _as_items(invoice_amounts)
    if not items:
        raise ValidationError("No invoices were given to allocate against.")

    # Lock the payment first, then the invoices in a stable order, so two
    # concurrent allocations serialise instead of both reading the same figures.
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.cancelled_at is not None:
        raise ValidationError("A cancelled payment cannot be allocated.")

    requested = {}
    for invoice, amount in items:
        amount = money(amount)
        if amount <= ZERO:
            raise ValidationError("An allocation must be greater than zero.")
        if invoice.pk in requested:
            raise ValidationError(
                f"Invoice {invoice.invoice_number} appears twice in one allocation."
            )
        requested[invoice.pk] = amount

    total = sum(requested.values(), ZERO)
    unapplied = payment_unapplied(payment)
    if total > unapplied:
        raise ValidationError(
            f"Only {unapplied} remains unapplied on this payment; {total} requested."
        )

    locked = Invoice.objects.select_for_update().filter(pk__in=requested).order_by("pk")
    allocations = []
    for invoice in locked:
        amount = requested[invoice.pk]

        if invoice.is_cancelled:
            raise ValidationError(
                f"Invoice {invoice.invoice_number} is cancelled and cannot be paid."
            )
        if invoice.agreement.booking.student_id != payment.student_id:
            raise ValidationError(
                f"Invoice {invoice.invoice_number} belongs to another student."
            )
        if payment.allocations.filter(invoice=invoice).exists():
            raise ValidationError(
                f"This payment is already allocated to {invoice.invoice_number}."
            )

        still_owed = invoice_outstanding(invoice)
        if amount > still_owed:
            raise ValidationError(
                f"Only {still_owed} is outstanding on {invoice.invoice_number}; "
                f"{amount} requested."
            )

        allocations.append(
            PaymentAllocation(payment=payment, invoice=invoice, amount=amount)
        )

    if len(allocations) != len(requested):
        raise ValidationError("One of the invoices no longer exists.")

    PaymentAllocation.objects.bulk_create(allocations)
    log_action(
        actor,
        "payment_allocated",
        payment,
        details={
            "allocations": [
                {"invoice_id": row.invoice_id, "amount": str(row.amount)}
                for row in allocations
            ]
        },
    )
    return allocations


@transaction.atomic
def cancel_payment(payment, *, reason, actor):
    """Reverse a payment without erasing it.

    The allocations stay on record; because balances ignore cancelled payments,
    the money they applied is owed again.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Record why the payment is being cancelled.")

    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.cancelled_at is not None:
        raise ValidationError("This payment is already cancelled.")

    payment.cancelled_at = timezone.now()
    payment.cancel_reason = reason
    payment.save(update_fields=["cancelled_at", "cancel_reason"])
    log_action(actor, "payment_cancelled", payment)
    return payment


# --------------------------------------------------------------------------- #
# Deposits
# --------------------------------------------------------------------------- #


def deposit_deducted(deposit):
    total = deposit.deductions.aggregate(total=Sum("amount"))["total"] or ZERO
    return money(total)


def deposit_held(deposit):
    """Funds still held: received, less deductions, less anything refunded."""
    received = deposit.amount_received or ZERO
    refunded = deposit.amount_refunded or ZERO
    return money(received - deposit_deducted(deposit) - refunded)


@transaction.atomic
def record_deposit_receipt(deposit, *, amount, received_on, actor):
    locked = Deposit.objects.select_for_update().get(pk=deposit.pk)
    amount = money(amount)
    if amount <= ZERO:
        raise ValidationError("A deposit receipt must be greater than zero.")
    if locked.amount_received is not None:
        raise ValidationError("This deposit has already been received.")

    locked.amount_received = amount
    locked.received_on = received_on
    locked.save(update_fields=["amount_received", "received_on"])

    # Keep the caller's instance current: it is the object they will go on to
    # pass to deposit_held() or render, and a stale copy reads as unreceived.
    deposit.amount_received = locked.amount_received
    deposit.received_on = locked.received_on
    log_action(actor, "deposit_received", deposit)
    return deposit


@transaction.atomic
def deduct_from_deposit(
    deposit, *, reason, amount, actor, inspection_item=None, invoice=None
):
    """Record a deduction against funds held. Cannot exceed what is held."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A deduction reason is required.")

    deposit = Deposit.objects.select_for_update().get(pk=deposit.pk)
    amount = money(amount)
    if amount <= ZERO:
        raise ValidationError("A deduction must be greater than zero.")
    if deposit.amount_received is None:
        raise ValidationError("Record the deposit as received before deducting from it.")
    if deposit.amount_refunded is not None:
        raise ValidationError(
            "This deposit has been refunded; it can no longer be deducted from."
        )

    if invoice is not None and (
        invoice.agreement.booking.student_id != deposit.booking.student_id
    ):
        raise ValidationError("That invoice belongs to another student.")
    if inspection_item is not None and (
        inspection_item.inspection.booking_id != deposit.booking_id
    ):
        raise ValidationError("That inspection belongs to another booking.")

    held = deposit_held(deposit)
    if amount > held:
        raise ValidationError(
            f"Only {held} is still held on this deposit; {amount} requested."
        )

    deduction = DepositDeduction.objects.create(
        deposit=deposit,
        reason=reason,
        amount=amount,
        inspection_item=inspection_item,
        invoice=invoice,
    )
    log_action(actor, "deposit_deducted", deduction)
    return deduction


@transaction.atomic
def refund_deposit(deposit, *, amount, refunded_on, actor):
    """Close a deposit by returning everything still held.

    The schema stores a single ``amount_refunded``, so a refund is a one-off
    closing event and must settle the whole remaining balance. A smaller amount
    is refused rather than accepted: recording it would mark the deposit
    refunded while stranding the remainder, with no field left to return it in.

    Refund the rest in instalments only by first recording the retained part as
    a deduction, which keeps the arithmetic auditable. Supporting genuinely
    partial refunds would need a refund ledger table, which is a schema change
    for the lead to approve.
    """
    locked = Deposit.objects.select_for_update().get(pk=deposit.pk)
    amount = money(amount)
    if locked.amount_received is None:
        raise ValidationError("Nothing has been received to refund.")
    if locked.amount_refunded is not None:
        raise ValidationError("This deposit has already been refunded.")

    held = deposit_held(locked)
    if amount != held:
        raise ValidationError(
            f"A refund closes the deposit, so it must return the whole {held} "
            f"still held; {amount} requested. Record anything being withheld as "
            f"a deduction first."
        )

    locked.amount_refunded = amount
    locked.refunded_on = refunded_on
    locked.save(update_fields=["amount_refunded", "refunded_on"])

    deposit.amount_refunded = locked.amount_refunded
    deposit.refunded_on = locked.refunded_on
    log_action(actor, "deposit_refunded", deposit)
    return deposit
