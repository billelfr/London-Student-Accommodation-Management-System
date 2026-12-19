from decimal import Decimal
from uuid import uuid4

from django import forms
from django.db.models import Sum
from django.utils import timezone

from apps.agreements.models import AgreementStatus, InspectionItem

from .models import (
    Deposit,
    DepositDeduction,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
)


# Finding F-06: the SQL baseline stores `method` as free text. These choices give the
# form a controlled list without a migration; promoting them to a reference table
# remains an open decision in docs/schema-finance-operations.md.
PAYMENT_METHOD_CHOICES = (
    ("bank_transfer", "Bank transfer"),
    ("card", "Card"),
    ("direct_debit", "Direct debit"),
    ("cash", "Cash"),
    ("cheque", "Cheque"),
)


def _reference_number(prefix):
    return f"{prefix}-{timezone.now():%Y%m%d}-{uuid4().hex[:6].upper()}"


class InvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = (
            "agreement",
            "invoice_number",
            "period_start",
            "period_end",
            "due_date",
        )
        widgets = {
            "period_start": forms.DateInput(attrs={"type": "date"}),
            "period_end": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
        }
        help_texts = {
            "invoice_number": "Leave blank to generate one automatically.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["agreement"].queryset = (
            self.fields["agreement"]
            .queryset.select_related("booking__student__user", "booking__accommodation")
            .order_by("-id")
        )
        self.fields["invoice_number"].required = False

    def clean_invoice_number(self):
        """Mitigates finding F-01 at the form boundary.

        The column is nullable and unique, so a blank string would collide with the
        next blank one while NULLs would not. Always store a real number instead.
        """
        number = (self.cleaned_data.get("invoice_number") or "").strip()
        return number or _reference_number("INV")

    def clean(self):
        cleaned_data = super().clean()
        period_start = cleaned_data.get("period_start")
        period_end = cleaned_data.get("period_end")
        due_date = cleaned_data.get("due_date")

        if period_start and period_end and period_end < period_start:
            self.add_error(
                "period_end", "The period end cannot be before the period start."
            )
        # Finding F-08: not a database constraint yet, enforced here in the meantime.
        if period_start and due_date and due_date < period_start:
            self.add_error(
                "due_date", "The due date cannot be before the period starts."
            )
        return cleaned_data


class InvoiceLineForm(forms.ModelForm):
    class Meta:
        model = InvoiceLine
        fields = ("label", "amount")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount < 0:
            raise forms.ValidationError("An invoice line cannot be negative.")
        return amount


class PaymentForm(forms.ModelForm):
    method = forms.ChoiceField(choices=PAYMENT_METHOD_CHOICES)

    class Meta:
        model = Payment
        fields = (
            "student",
            "paid_on",
            "amount",
            "method",
            "reference",
            "receipt_number",
        )
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"})}
        help_texts = {
            "receipt_number": "Leave blank to generate one automatically.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = self.fields["student"].queryset.select_related(
            "user"
        )
        self.fields["receipt_number"].required = False

    def clean_receipt_number(self):
        number = (self.cleaned_data.get("receipt_number") or "").strip()
        return number or _reference_number("RCP")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("A payment must be greater than zero.")
        return amount


class PaymentCancelForm(forms.Form):
    """Payments are cancelled with a reason, never deleted (brief section 5.2)."""

    cancel_reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Recorded against the payment; the financial history is kept.",
    )


class PaymentAllocationForm(forms.ModelForm):
    class Meta:
        model = PaymentAllocation
        fields = ("invoice", "amount")

    def __init__(self, *args, payment, **kwargs):
        """`payment` is required: without it the invoice scope below cannot be
        applied, and an unscoped queryset would let one student's money be
        applied to another student's invoice."""
        super().__init__(*args, **kwargs)
        self.payment = payment
        self.fields["invoice"].queryset = (
            Invoice.objects.filter(
                is_cancelled=False,
                agreement__booking__student=payment.student,
            )
            .select_related("agreement__booking__student__user")
            .order_by("-id")
        )

    def clean(self):
        cleaned_data = super().clean()
        invoice = cleaned_data.get("invoice")
        amount = cleaned_data.get("amount")

        if amount is not None and amount <= 0:
            self.add_error("amount", "An allocation must be greater than zero.")
            return cleaned_data

        if invoice is None or amount is None:
            return cleaned_data

        # Restated here as well as in the queryset: the rule is about money, so it
        # should not depend on how the form happened to be constructed.
        if invoice.agreement.booking.student_id != self.payment.student_id:
            raise forms.ValidationError(
                "That invoice belongs to another student. A payment can only be "
                "allocated to the account it was received for."
            )

        if self.payment.cancelled_at is not None:
            raise forms.ValidationError("A cancelled payment cannot be allocated.")

        if self.payment.allocations.filter(invoice=invoice).exists():
            self.add_error(
                "invoice",
                "This payment is already allocated to that invoice; edit the existing "
                "allocation instead.",
            )
            return cleaned_data

        unapplied = self.payment.amount - (
            self.payment.allocations.aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )
        if amount > unapplied:
            self.add_error(
                "amount", f"Only {unapplied} remains unapplied on this payment."
            )

        invoice_total = invoice.lines.aggregate(total=Sum("amount"))[
            "total"
        ] or Decimal("0.00")
        invoice_allocated = invoice.payment_allocations.filter(
            payment__cancelled_at__isnull=True
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        outstanding = invoice_total - invoice_allocated
        if amount > outstanding:
            self.add_error(
                "amount", f"Only {outstanding} is still outstanding on that invoice."
            )

        return cleaned_data


class DepositForm(forms.ModelForm):
    class Meta:
        model = Deposit
        fields = (
            "booking",
            "amount_received",
            "received_on",
            "amount_refunded",
            "refunded_on",
        )
        widgets = {
            "received_on": forms.DateInput(attrs={"type": "date"}),
            "refunded_on": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["booking"].queryset = self.fields["booking"].queryset.select_related(
            "student__user", "accommodation"
        )
        self.fields["booking"].help_text = (
            "The required amount is taken from the latest accepted agreement."
        )
        if self.instance.pk:
            self.fields["booking"].disabled = True
        self._agreement = None

    def clean(self):
        cleaned_data = super().clean()
        booking = cleaned_data.get("booking")
        if booking and not self.instance.pk:
            self._agreement = (
                booking.agreements.filter(
                    status__in=(
                        AgreementStatus.ACCEPTED,
                        AgreementStatus.ACTIVE,
                        AgreementStatus.COMPLETED,
                    )
                )
                .order_by("-version")
                .first()
            )
            if self._agreement is None:
                self.add_error(
                    "booking",
                    "An accepted agreement is required before recording its deposit.",
                )
            elif self._agreement.deposit_amount is None:
                self.add_error(
                    "booking",
                    "The accepted agreement does not specify a deposit amount.",
                )

        received = cleaned_data.get("amount_received")
        refunded = cleaned_data.get("amount_refunded")
        received_on = cleaned_data.get("received_on")
        refunded_on = cleaned_data.get("refunded_on")

        if received is not None and received_on is None:
            self.add_error("received_on", "Record the date the deposit was received.")
        if refunded is not None and refunded_on is None:
            self.add_error("refunded_on", "Record the date the deposit was refunded.")

        # Finding F-04: the full invariant (refund + deductions <= received) is a
        # P3-04 service rule; this is the part expressible on a single form.
        if refunded is not None:
            if received is None:
                self.add_error(
                    "amount_refunded", "Nothing has been received to refund yet."
                )
            elif refunded > received:
                self.add_error(
                    "amount_refunded",
                    "The refund cannot be greater than the amount received.",
                )
        return cleaned_data

    def save(self, commit=True):
        deposit = super().save(commit=False)
        if not self.instance.pk and self._agreement is not None:
            deposit.amount_required = self._agreement.deposit_amount
        if commit:
            deposit.save()
            self.save_m2m()
        return deposit


class DepositDeductionForm(forms.ModelForm):
    class Meta:
        model = DepositDeduction
        fields = ("reason", "amount", "inspection_item", "invoice")

    def __init__(self, *args, deposit, **kwargs):
        """`deposit` is required for the same reason as PaymentAllocationForm:
        both related fields must be scoped to this deposit's booking, or a
        deduction could cite another student's invoice or an unrelated
        inspection."""
        super().__init__(*args, **kwargs)
        self.deposit = deposit
        self.fields["inspection_item"].required = False
        self.fields["invoice"].required = False
        self.fields["inspection_item"].queryset = InspectionItem.objects.filter(
            inspection__booking=deposit.booking
        ).select_related("inspection")
        self.fields["invoice"].queryset = Invoice.objects.filter(
            agreement__booking__student=deposit.booking.student_id
        ).order_by("-id")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount < 0:
            raise forms.ValidationError("A deduction cannot be negative.")
        return amount

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")
        invoice = cleaned_data.get("invoice")
        inspection_item = cleaned_data.get("inspection_item")

        if invoice is not None and (
            invoice.agreement.booking.student_id != self.deposit.booking.student_id
        ):
            self.add_error("invoice", "That invoice belongs to another student.")

        if inspection_item is not None and (
            inspection_item.inspection.booking_id != self.deposit.booking_id
        ):
            self.add_error(
                "inspection_item", "That inspection belongs to another booking."
            )

        if amount is None:
            return cleaned_data

        received = self.deposit.amount_received
        if received is None:
            raise forms.ValidationError(
                "Record the deposit as received before deducting from it."
            )

        already = self.deposit.deductions.aggregate(total=Sum("amount"))[
            "total"
        ] or Decimal("0.00")
        if already + amount > received:
            self.add_error(
                "amount",
                f"Deductions would exceed the {received} held; "
                f"{received - already} remains.",
            )
        return cleaned_data
