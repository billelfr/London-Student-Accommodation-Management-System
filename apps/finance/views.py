from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, DecimalField, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.permissions import role_required
from apps.accounts.services import log_action
from apps.students.services import get_or_create_student_profile

from .forms import (
    PAYMENT_METHOD_CHOICES,
    DepositDeductionForm,
    DepositForm,
    DepositRefundForm,
    DepositReceiptForm,
    InvoiceForm,
    InvoiceGenerationForm,
    InvoiceLineForm,
    PaymentAllocationForm,
    PaymentCancelForm,
    PaymentForm,
)
from .models import Deposit, Invoice, InvoiceLine, Payment, PaymentAllocation
from .services import (
    allocate_payment,
    cancel_payment,
    deduct_from_deposit,
    deposit_held,
    generate_invoices,
    payment_unapplied,
    record_deposit_receipt,
    refund_deposit,
)


# Must match the names created by `manage.py seed_roles`; the tests seed through that
# command so the two cannot drift apart unnoticed.
FINANCE_ROLES = ("finance", "manager")

MONEY = DecimalField(max_digits=12, decimal_places=2)
ZERO = Value(Decimal("0.00"), output_field=MONEY)


def _money_subquery(queryset):
    return Coalesce(
        Subquery(
            queryset.values("invoice").annotate(total=Sum("amount")).values("total"),
            output_field=MONEY,
        ),
        ZERO,
        output_field=MONEY,
    )


def invoices_with_totals():
    """Invoices annotated with their line total, allocated amount and balance.

    Cancelled payments are excluded from the allocated amount. That is the
    provisional reading of finding F-05 in docs/schema-finance-operations.md, which
    is still awaiting a decision from the lead. The canonical balance calculation
    belongs to `outstanding_balance` in P3-04; this annotation exists so operational
    lists can show a figure, and should be replaced by that service when it lands.
    """
    return Invoice.objects.annotate(
        total_amount=_money_subquery(InvoiceLine.objects.filter(invoice=OuterRef("pk"))),
        allocated_amount=_money_subquery(
            PaymentAllocation.objects.filter(
                invoice=OuterRef("pk"), payment__cancelled_at__isnull=True
            )
        ),
    ).annotate(
        balance=Case(
            When(is_cancelled=True, then=Value(Decimal("0.00"), output_field=MONEY)),
            default=F("total_amount") - F("allocated_amount"),
            output_field=MONEY,
        )
    )


def _invoice_is_editable(invoice):
    """Issued or cancelled invoices are frozen, to preserve financial history."""
    return invoice.issued_at is None and not invoice.is_cancelled


def _payment_unapplied(payment):
    return payment_unapplied(payment)


# --------------------------------------------------------------------------- #
# Invoices
# --------------------------------------------------------------------------- #


@login_required
@role_required(*FINANCE_ROLES)
def invoice_list(request):
    query = request.GET.get("q", "").strip()
    residence = request.GET.get("residence", "").strip()
    state = request.GET.get("state", "").strip()
    due_before = request.GET.get("due_before", "").strip()

    invoices = invoices_with_totals().select_related(
        "agreement__booking__student__user",
        "agreement__booking__accommodation__floor__building__residence",
    ).order_by("-due_date", "-id")

    if query:
        invoices = invoices.filter(
            Q(invoice_number__icontains=query)
            | Q(agreement__booking__student__user__first_name__icontains=query)
            | Q(agreement__booking__student__user__last_name__icontains=query)
            | Q(agreement__booking__student__user__email__icontains=query)
        )
    if residence:
        invoices = invoices.filter(
            agreement__booking__accommodation__floor__building__residence_id=residence
        )
    if due_before:
        invoices = invoices.filter(due_date__lte=due_before)

    today = timezone.localdate()
    if state == "cancelled":
        invoices = invoices.filter(is_cancelled=True)
    elif state == "paid":
        invoices = invoices.filter(is_cancelled=False, balance__lte=0)
    elif state == "partial":
        invoices = invoices.filter(
            is_cancelled=False, allocated_amount__gt=0, balance__gt=0
        )
    elif state == "unpaid":
        invoices = invoices.filter(
            is_cancelled=False, allocated_amount__lte=0, balance__gt=0
        )
    elif state == "overdue":
        invoices = invoices.filter(
            is_cancelled=False, balance__gt=0, due_date__lt=today
        )

    totals = invoices.aggregate(
        billed=Coalesce(Sum("total_amount"), ZERO, output_field=MONEY),
        outstanding=Coalesce(Sum("balance"), ZERO, output_field=MONEY),
    )

    return render(
        request,
        "finance/invoice_list.html",
        {
            "invoices": invoices,
            "query": query,
            "selected_residence": residence,
            "selected_state": state,
            "due_before": due_before,
            "totals": totals,
            "today": today,
            "residences": _residence_choices(),
            "states": (
                ("unpaid", "Unpaid"),
                ("partial", "Partially paid"),
                ("paid", "Paid"),
                ("overdue", "Overdue"),
                ("cancelled", "Cancelled"),
            ),
        },
    )


def _residence_choices():
    from apps.properties.models import Residence

    return Residence.objects.order_by("name").values_list("id", "name")


@login_required
@role_required(*FINANCE_ROLES)
def invoice_detail(request, pk):
    invoice = get_object_or_404(
        invoices_with_totals().select_related(
            "agreement__booking__student__user",
            "agreement__booking__accommodation",
        ),
        pk=pk,
    )
    return render(
        request,
        "finance/invoice_detail.html",
        {
            "invoice": invoice,
            "lines": invoice.lines.order_by("id"),
            "allocations": invoice.payment_allocations.select_related(
                "payment"
            ).order_by("id"),
            "line_form": InvoiceLineForm(),
            "editable": _invoice_is_editable(invoice),
        },
    )


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def invoice_create(request):
    if request.method == "POST":
        form = InvoiceForm(request.POST)
        if form.is_valid():
            invoice = form.save()
            log_action(request.user, "invoice_created", invoice)
            messages.success(request, f"Invoice {invoice.invoice_number} created.")
            return redirect("finance:invoice_detail", pk=invoice.pk)
    else:
        form = InvoiceForm()
    return render(
        request, "finance/invoice_form.html", {"form": form, "invoice": None}
    )


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def invoice_edit(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if not _invoice_is_editable(invoice):
        messages.error(
            request, "An issued or cancelled invoice cannot be edited."
        )
        return redirect("finance:invoice_detail", pk=invoice.pk)

    if request.method == "POST":
        form = InvoiceForm(request.POST, instance=invoice)
        if form.is_valid():
            form.save()
            log_action(request.user, "invoice_updated", invoice)
            messages.success(request, "Invoice updated.")
            return redirect("finance:invoice_detail", pk=invoice.pk)
    else:
        form = InvoiceForm(instance=invoice)
    return render(
        request, "finance/invoice_form.html", {"form": form, "invoice": invoice}
    )


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def invoice_add_line(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        if not _invoice_is_editable(invoice):
            messages.error(request, "An issued or cancelled invoice cannot be edited.")
        else:
            form = InvoiceLineForm(request.POST)
            if form.is_valid():
                line = form.save(commit=False)
                line.invoice = invoice
                line.save()
                log_action(request.user, "invoice_line_added", line)
                messages.success(request, "Line added.")
            else:
                messages.error(request, "The line could not be added; check the values.")
    return redirect("finance:invoice_detail", pk=invoice.pk)


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def invoice_remove_line(request, pk, line_pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        if not _invoice_is_editable(invoice):
            messages.error(request, "An issued or cancelled invoice cannot be edited.")
        else:
            line = get_object_or_404(InvoiceLine, pk=line_pk, invoice=invoice)
            line.delete()
            log_action(request.user, "invoice_line_removed", line)
            messages.success(request, "Line removed.")
    return redirect("finance:invoice_detail", pk=invoice.pk)


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def invoice_issue(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        if not _invoice_is_editable(invoice):
            messages.error(request, "This invoice has already been issued or cancelled.")
        elif not invoice.lines.exists():
            messages.error(request, "Add at least one line before issuing.")
        else:
            invoice.issued_at = timezone.now()
            invoice.save(update_fields=["issued_at"])
            log_action(request.user, "invoice_issued", invoice)
            messages.success(request, f"Invoice {invoice.invoice_number} issued.")
    return redirect("finance:invoice_detail", pk=invoice.pk)


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def invoice_cancel(request, pk):
    """Invoices are cancelled rather than deleted, so the history survives."""
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        if invoice.is_cancelled:
            messages.info(request, "This invoice is already cancelled.")
        else:
            invoice.is_cancelled = True
            invoice.save(update_fields=["is_cancelled"])
            log_action(request.user, "invoice_cancelled", invoice)
            messages.success(request, f"Invoice {invoice.invoice_number} cancelled.")
    return redirect("finance:invoice_detail", pk=invoice.pk)


# --------------------------------------------------------------------------- #
# Payments
# --------------------------------------------------------------------------- #


@login_required
@role_required(*FINANCE_ROLES)
def payment_list(request):
    query = request.GET.get("q", "").strip()
    method = request.GET.get("method", "").strip()
    recorded_by = request.GET.get("recorded_by", "").strip()
    paid_from = request.GET.get("paid_from", "").strip()
    paid_to = request.GET.get("paid_to", "").strip()

    payments = Payment.objects.select_related("student__user", "recorded_by").order_by(
        "-paid_on", "-id"
    )

    if query:
        payments = payments.filter(
            Q(receipt_number__icontains=query)
            | Q(reference__icontains=query)
            | Q(student__user__first_name__icontains=query)
            | Q(student__user__last_name__icontains=query)
            | Q(student__user__email__icontains=query)
        )
    if method:
        payments = payments.filter(method=method)
    if recorded_by:
        payments = payments.filter(recorded_by_id=recorded_by)
    if paid_from:
        payments = payments.filter(paid_on__gte=paid_from)
    if paid_to:
        payments = payments.filter(paid_on__lte=paid_to)

    received = payments.filter(cancelled_at__isnull=True).aggregate(
        total=Coalesce(Sum("amount"), ZERO, output_field=MONEY)
    )["total"]

    return render(
        request,
        "finance/payment_list.html",
        {
            "payments": payments,
            "query": query,
            "selected_method": method,
            "selected_recorder": recorded_by,
            "paid_from": paid_from,
            "paid_to": paid_to,
            "received_total": received,
            "recorders": _recorder_choices(),
            "payment_methods": PAYMENT_METHOD_CHOICES,
        },
    )


def _recorder_choices():
    return (
        Payment.objects.select_related("recorded_by")
        .values_list("recorded_by_id", "recorded_by__email")
        .distinct()
        .order_by("recorded_by__email")
    )


@login_required
@role_required(*FINANCE_ROLES)
def payment_detail(request, pk):
    payment = get_object_or_404(
        Payment.objects.select_related("student__user", "recorded_by"), pk=pk
    )
    return render(
        request,
        "finance/payment_detail.html",
        {
            "payment": payment,
            "allocations": payment.allocations.select_related("invoice").order_by("id"),
            "unapplied": _payment_unapplied(payment),
            "allocation_form": PaymentAllocationForm(payment=payment),
        },
    )


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def payment_create(request):
    if request.method == "POST":
        form = PaymentForm(request.POST)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.recorded_by = request.user
            payment.save()
            log_action(request.user, "payment_recorded", payment)
            messages.success(
                request, f"Receipt {payment.receipt_number} recorded."
            )
            return redirect("finance:payment_detail", pk=payment.pk)
    else:
        form = PaymentForm(initial={"paid_on": timezone.localdate()})
    return render(request, "finance/payment_form.html", {"form": form})


@login_required
@role_required(*FINANCE_ROLES)
def payment_allocate(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    if payment.cancelled_at is not None:
        # The form enforces this too; refusing here keeps the error visible, because
        # the detail template hides the allocation form for cancelled payments.
        messages.error(request, "A cancelled payment cannot be allocated.")
        return redirect("finance:payment_detail", pk=payment.pk)

    if request.method == "POST":
        form = PaymentAllocationForm(request.POST, payment=payment)
        if form.is_valid():
            # The form has already checked the same rules for field-level errors;
            # the service is the authority, and takes row locks before it does.
            try:
                allocate_payment(
                    payment,
                    {form.cleaned_data["invoice"]: form.cleaned_data["amount"]},
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(request, "Payment allocated to invoice.")
                return redirect("finance:payment_detail", pk=payment.pk)
    else:
        form = PaymentAllocationForm(payment=payment)

    return render(
        request,
        "finance/payment_detail.html",
        {
            "payment": payment,
            "allocations": payment.allocations.select_related("invoice").order_by("id"),
            "unapplied": _payment_unapplied(payment),
            "allocation_form": form,
        },
    )


@login_required
@role_required(*FINANCE_ROLES)
def payment_cancel(request, pk):
    """Cancellation is traced and keeps the payment and its allocations on record."""
    payment = get_object_or_404(Payment, pk=pk)
    if payment.cancelled_at is not None:
        messages.info(request, "This payment is already cancelled.")
        return redirect("finance:payment_detail", pk=payment.pk)

    if request.method == "POST":
        form = PaymentCancelForm(request.POST)
        if form.is_valid():
            try:
                cancel_payment(
                    payment,
                    reason=form.cleaned_data["cancel_reason"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(
                    request, f"Receipt {payment.receipt_number} cancelled."
                )
                return redirect("finance:payment_detail", pk=payment.pk)
    else:
        form = PaymentCancelForm()

    return render(
        request, "finance/payment_cancel.html", {"payment": payment, "form": form}
    )


# --------------------------------------------------------------------------- #
# Deposits
# --------------------------------------------------------------------------- #


@login_required
@role_required(*FINANCE_ROLES)
def deposit_list(request):
    query = request.GET.get("q", "").strip()
    state = request.GET.get("state", "").strip()

    deposits = Deposit.objects.select_related(
        "booking__student__user", "booking__accommodation"
    ).annotate(
        deducted=Coalesce(Sum("deductions__amount"), ZERO, output_field=MONEY)
    ).order_by("-id")

    if query:
        deposits = deposits.filter(
            Q(booking__student__user__first_name__icontains=query)
            | Q(booking__student__user__last_name__icontains=query)
            | Q(booking__student__user__email__icontains=query)
            | Q(booking__accommodation__code__icontains=query)
        )
    if state == "awaiting":
        deposits = deposits.filter(amount_received__isnull=True)
    elif state == "held":
        deposits = deposits.filter(
            amount_received__isnull=False, amount_refunded__isnull=True
        )
    elif state == "refunded":
        deposits = deposits.filter(amount_refunded__isnull=False)

    return render(
        request,
        "finance/deposit_list.html",
        {
            "deposits": deposits,
            "query": query,
            "selected_state": state,
            "states": (
                ("awaiting", "Awaiting receipt"),
                ("held", "Held"),
                ("refunded", "Refunded"),
            ),
        },
    )


@login_required
@role_required(*FINANCE_ROLES)
def deposit_detail(request, pk):
    deposit = get_object_or_404(
        Deposit.objects.select_related("booking__student__user", "booking__accommodation"),
        pk=pk,
    )
    deducted = deposit.deductions.aggregate(total=Sum("amount"))["total"] or Decimal(
        "0.00"
    )
    return render(
        request,
        "finance/deposit_detail.html",
        {
            "deposit": deposit,
            "deductions": deposit.deductions.select_related("invoice").order_by("id"),
            "deducted": deducted,
            "remaining": deposit_held(deposit),
            "deduction_form": DepositDeductionForm(deposit=deposit),
        },
    )


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def deposit_create(request):
    if request.method == "POST":
        form = DepositForm(request.POST)
        if form.is_valid():
            deposit = form.save()
            log_action(request.user, "deposit_created", deposit)
            messages.success(request, "Deposit recorded.")
            return redirect("finance:deposit_detail", pk=deposit.pk)
    else:
        form = DepositForm()
    return render(
        request, "finance/deposit_form.html", {"form": form, "deposit": None}
    )


@login_required
@role_required(*FINANCE_ROLES)
@transaction.atomic
def deposit_edit(request, pk):
    deposit = get_object_or_404(Deposit, pk=pk)
    if request.method == "POST":
        form = DepositForm(request.POST, instance=deposit)
        if form.is_valid():
            form.save()
            log_action(request.user, "deposit_updated", deposit)
            messages.success(request, "Deposit updated.")
            return redirect("finance:deposit_detail", pk=deposit.pk)
    else:
        form = DepositForm(instance=deposit)
    return render(
        request, "finance/deposit_form.html", {"form": form, "deposit": deposit}
    )


@login_required
@role_required(*FINANCE_ROLES)
def deposit_add_deduction(request, pk):
    deposit = get_object_or_404(Deposit, pk=pk)
    if request.method == "POST":
        form = DepositDeductionForm(request.POST, deposit=deposit)
        if form.is_valid():
            try:
                deduct_from_deposit(
                    deposit,
                    reason=form.cleaned_data["reason"],
                    amount=form.cleaned_data["amount"],
                    actor=request.user,
                    inspection_item=form.cleaned_data.get("inspection_item"),
                    invoice=form.cleaned_data.get("invoice"),
                )
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(request, "Deduction recorded.")
                return redirect("finance:deposit_detail", pk=deposit.pk)

        deducted = deposit.deductions.aggregate(total=Sum("amount"))[
            "total"
        ] or Decimal("0.00")
        return render(
            request,
            "finance/deposit_detail.html",
            {
                "deposit": deposit,
                "deductions": deposit.deductions.select_related("invoice").order_by("id"),
                "deducted": deducted,
                "remaining": deposit_held(deposit),
                "deduction_form": form,
            },
        )
    return redirect("finance:deposit_detail", pk=deposit.pk)


@login_required
@role_required(*FINANCE_ROLES)
def deposit_receive(request, pk):
    deposit = get_object_or_404(Deposit, pk=pk)
    if request.method == "POST":
        form = DepositReceiptForm(request.POST)
        if form.is_valid():
            try:
                record_deposit_receipt(
                    deposit,
                    amount=form.cleaned_data["amount"],
                    received_on=form.cleaned_data["received_on"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(request, "Deposit receipt recorded.")
                return redirect("finance:deposit_detail", pk=deposit.pk)
    else:
        form = DepositReceiptForm(
            initial={
                "amount": deposit.amount_required,
                "received_on": timezone.localdate(),
            }
        )
    return render(
        request,
        "finance/deposit_event_form.html",
        {"deposit": deposit, "form": form, "title": "Record deposit receipt"},
    )


@login_required
@role_required(*FINANCE_ROLES)
def deposit_refund(request, pk):
    deposit = get_object_or_404(Deposit, pk=pk)
    if request.method == "POST":
        form = DepositRefundForm(request.POST)
        if form.is_valid():
            try:
                refund_deposit(
                    deposit,
                    amount=form.cleaned_data["amount"],
                    refunded_on=form.cleaned_data["refunded_on"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(request, "Deposit refund recorded.")
                return redirect("finance:deposit_detail", pk=deposit.pk)
    else:
        form = DepositRefundForm(
            initial={
                "amount": deposit_held(deposit),
                "refunded_on": timezone.localdate(),
            }
        )
    return render(
        request,
        "finance/deposit_event_form.html",
        {"deposit": deposit, "form": form, "title": "Refund deposit"},
    )


@login_required
@role_required(*FINANCE_ROLES)
def invoice_generate(request):
    """Run the billing schedule for one agreement, up to a chosen date."""
    if request.method == "POST":
        form = InvoiceGenerationForm(request.POST)
        if form.is_valid():
            try:
                created = generate_invoices(
                    form.cleaned_data["agreement"],
                    through_date=form.cleaned_data["through_date"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                if created:
                    messages.success(
                        request, f"{len(created)} invoice(s) generated."
                    )
                else:
                    messages.info(
                        request, "Every period up to that date is already invoiced."
                    )
                return redirect("finance:invoice_list")
    else:
        form = InvoiceGenerationForm(initial={"through_date": timezone.localdate()})
    return render(request, "finance/invoice_generate.html", {"form": form})


# --------------------------------------------------------------------------- #
# Student-facing
# --------------------------------------------------------------------------- #


@login_required
@role_required("student")
def my_invoices(request):
    student = get_or_create_student_profile(request.user)
    invoices = (
        invoices_with_totals()
        .filter(agreement__booking__student=student, is_cancelled=False)
        .select_related("agreement__booking__accommodation")
        .order_by("due_date")
    )
    outstanding = invoices.aggregate(
        total=Coalesce(Sum("balance"), ZERO, output_field=MONEY)
    )["total"]
    return render(
        request,
        "finance/my_invoices.html",
        {
            "invoices": invoices,
            "outstanding": outstanding,
            "today": timezone.localdate(),
        },
    )


@login_required
@role_required("student")
def my_payments(request):
    student = get_or_create_student_profile(request.user)
    payments = student.payments.select_related("recorded_by").order_by("-paid_on", "-id")
    return render(request, "finance/my_payments.html", {"payments": payments})
