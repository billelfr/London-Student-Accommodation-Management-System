from django.db import models
from django.db.models import F, Q


class Invoice(models.Model):
    agreement = models.ForeignKey(
        "agreements.Agreement", on_delete=models.PROTECT, related_name="invoices"
    )
    invoice_number = models.CharField(
        max_length=50, unique=True, null=True, blank=True
    )
    period_start = models.DateField()
    period_end = models.DateField()
    due_date = models.DateField()
    issued_at = models.DateTimeField(null=True, blank=True)
    is_cancelled = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(period_end__gte=F("period_start")),
                name="invoice_period_end_on_or_after_start",
            ),
            # Finding F-07: the idempotency key for generate_invoices. Scoped to
            # live invoices so a cancelled period can be regenerated.
            models.UniqueConstraint(
                fields=("agreement", "period_start", "period_end"),
                condition=Q(is_cancelled=False),
                name="unique_live_invoice_period_per_agreement",
            ),
        ]

    def __str__(self):
        return self.invoice_number or f"Invoice {self.pk}"


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="lines"
    )
    label = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0), name="invoice_line_amount_nonnegative"
            )
        ]

    def __str__(self):
        return f"{self.label}: {self.amount}"


class Payment(models.Model):
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="payments"
    )
    recorded_by = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, related_name="recorded_payments"
    )
    paid_on = models.DateField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=50)
    reference = models.CharField(max_length=100, blank=True)
    receipt_number = models.CharField(max_length=50, unique=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_amount_positive"
            )
        ]

    def __str__(self):
        return self.receipt_number


class PaymentAllocation(models.Model):
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="allocations"
    )
    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="payment_allocations"
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("payment", "invoice"), name="unique_payment_invoice_allocation"
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_allocation_amount_positive"
            ),
        ]

    def __str__(self):
        return f"{self.payment} -> {self.invoice}: {self.amount}"


class Deposit(models.Model):
    booking = models.OneToOneField(
        "bookings.Booking", on_delete=models.PROTECT, related_name="deposit"
    )
    amount_required = models.DecimalField(max_digits=10, decimal_places=2)
    amount_received = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    received_on = models.DateField(null=True, blank=True)
    amount_refunded = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    refunded_on = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_required__gte=0),
                name="deposit_amount_required_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(amount_received__isnull=True)
                | Q(amount_received__gte=0),
                name="deposit_amount_received_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(amount_refunded__isnull=True)
                | Q(amount_refunded__gte=0),
                name="deposit_amount_refunded_nonnegative",
            ),
        ]

    def __str__(self):
        return f"Deposit for {self.booking}"


class DepositDeduction(models.Model):
    deposit = models.ForeignKey(
        Deposit, on_delete=models.CASCADE, related_name="deductions"
    )
    reason = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    inspection_item = models.ForeignKey(
        "agreements.InspectionItem",
        on_delete=models.SET_NULL,
        related_name="deposit_deductions",
        null=True,
        blank=True,
    )
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.SET_NULL,
        related_name="deposit_deductions",
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="deposit_deduction_amount_nonnegative",
            )
        ]

    def __str__(self):
        return f"{self.reason}: {self.amount}"