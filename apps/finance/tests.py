"""Schema reconciliation tests for the finance app (task P1-04).

These tests assert the database behaviour claimed in docs/schema-finance-operations.md.
They are Phase 1 tests: they exercise constraints, uniqueness and deletion policy only,
not invoice or payment workflows, which belong to P3-04.

Constraint violations are database-level, so each one is wrapped in its own
``transaction.atomic`` block to keep the surrounding test transaction usable.
Run on PostgreSQL, not SQLite, per docs/conventions.md.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.agreements.models import Agreement, BillingUnit
from apps.bookings.models import Booking
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    Residence,
)
from apps.students.services import register_student

from .models import (
    Deposit,
    DepositDeduction,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
)


User = get_user_model()


class FinanceFixtureMixin:
    """Minimal agreement/booking chain needed to create finance rows."""

    @classmethod
    def setUpTestData(cls):
        cls.student = register_student(
            email="finance_student@example.com",
            password="StrongPass123!",
            first_name="Nadia",
            last_name="Bell",
        )
        cls.officer = User.objects.create_user(
            email="finance_officer@example.com",
            password="StrongPass123!",
        )
        residence = Residence.objects.create(
            code="FIN1",
            name="Southwark House",
            address="2 Southwark Street",
            borough="Southwark",
            postcode="SE1 1AA",
        )
        building = Building.objects.create(residence=residence, name="Block B")
        floor = Floor.objects.create(building=building, floor_number=2)
        room_type = AccommodationType.objects.create(name="Studio", capacity=1)
        cls.room = Accommodation.objects.create(
            code="FIN1-B-201",
            floor=floor,
            type=room_type,
            room_number="201",
            capacity=1,
        )
        cls.booking = Booking.objects.create(
            student=cls.student,
            accommodation=cls.room,
            start_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        cls.agreement = Agreement.objects.create(
            booking=cls.booking,
            rent_amount=Decimal("250.00"),
            billing_unit=BillingUnit.WEEK,
        )

    def make_invoice(self, **overrides):
        values = {
            "agreement": self.agreement,
            "invoice_number": None,
            "period_start": date(2026, 9, 15),
            "period_end": date(2026, 10, 14),
            "due_date": date(2026, 9, 1),
        }
        values.update(overrides)
        return Invoice.objects.create(**values)

    def make_payment(self, **overrides):
        values = {
            "student": self.student,
            "recorded_by": self.officer,
            "paid_on": date(2026, 9, 1),
            "amount": Decimal("1000.00"),
            "method": "bank_transfer",
            "receipt_number": "RCP-0001",
        }
        values.update(overrides)
        return Payment.objects.create(**values)

    def make_deposit(self, **overrides):
        values = {
            "booking": self.booking,
            "amount_required": Decimal("500.00"),
        }
        values.update(overrides)
        return Deposit.objects.create(**values)


class InvoiceConstraintTests(FinanceFixtureMixin, TestCase):
    def test_invoice_period_end_must_not_precede_start(self):
        """Constraint invoice_period_end_on_or_after_start (Django-only, not in SQL)."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_invoice(
                    period_start=date(2026, 10, 14),
                    period_end=date(2026, 9, 15),
                )

    def test_equal_period_start_and_end_is_allowed(self):
        invoice = self.make_invoice(
            period_start=date(2026, 9, 15), period_end=date(2026, 9, 15)
        )
        self.assertIsNotNone(invoice.pk)

    def test_invoice_number_is_unique_when_set(self):
        self.make_invoice(invoice_number="INV-0001")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_invoice(invoice_number="INV-0001")

    def test_multiple_null_invoice_numbers_are_allowed(self):
        """PostgreSQL treats NULLs as distinct, so unpaid-number invoices coexist."""
        self.make_invoice(invoice_number=None)
        self.make_invoice(invoice_number=None)
        self.assertEqual(Invoice.objects.filter(invoice_number__isnull=True).count(), 2)

    def test_blank_invoice_numbers_collide(self):
        """Documents finding F-01.

        ``invoice_number`` is null=True *and* blank=True, so a form saves "" rather
        than NULL. Two blank invoices then collide where two NULLs would not. If F-01
        is accepted and blank=True is dropped, this test should be replaced by one
        asserting the model rejects "" before it reaches the database.
        """
        self.make_invoice(invoice_number="")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_invoice(invoice_number="")


class FinanceAmountConstraintTests(FinanceFixtureMixin, TestCase):
    def test_invoice_line_amount_must_be_nonnegative(self):
        invoice = self.make_invoice()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                InvoiceLine.objects.create(
                    invoice=invoice, label="Rent", amount=Decimal("-1.00")
                )

    def test_zero_invoice_line_amount_is_allowed(self):
        invoice = self.make_invoice()
        line = InvoiceLine.objects.create(
            invoice=invoice, label="Waived charge", amount=Decimal("0.00")
        )
        self.assertIsNotNone(line.pk)

    def test_payment_amount_must_be_strictly_positive(self):
        for amount in (Decimal("0.00"), Decimal("-5.00")):
            with self.subTest(amount=amount):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self.make_payment(
                            amount=amount, receipt_number=f"RCP-{amount}"
                        )

    def test_payment_receipt_number_is_unique(self):
        self.make_payment(receipt_number="RCP-0100")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_payment(receipt_number="RCP-0100")

    def test_allocation_amount_must_be_strictly_positive(self):
        invoice = self.make_invoice()
        payment = self.make_payment()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAllocation.objects.create(
                    payment=payment, invoice=invoice, amount=Decimal("0.00")
                )

    def test_deposit_amounts_must_be_nonnegative(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_deposit(amount_required=Decimal("-1.00"))

    def test_deposit_received_and_refunded_may_be_null(self):
        deposit = self.make_deposit()
        self.assertIsNone(deposit.amount_received)
        self.assertIsNone(deposit.amount_refunded)

    def test_deposit_deduction_amount_must_be_nonnegative(self):
        deposit = self.make_deposit(amount_received=Decimal("500.00"))
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DepositDeduction.objects.create(
                    deposit=deposit, reason="Damage", amount=Decimal("-10.00")
                )


class PaymentAllocationKeyTests(FinanceFixtureMixin, TestCase):
    """SQL declares a composite PK on (payment_id, invoice_id).

    Django maps that to a surrogate key plus a unique constraint
    (schema-reconciliation.md §6.4). These tests prove the guarantee survives.
    """

    def test_duplicate_payment_invoice_allocation_is_rejected(self):
        invoice = self.make_invoice()
        payment = self.make_payment()
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount=Decimal("100.00")
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentAllocation.objects.create(
                    payment=payment, invoice=invoice, amount=Decimal("50.00")
                )

    def test_one_payment_may_be_allocated_across_several_invoices(self):
        payment = self.make_payment()
        first = self.make_invoice(invoice_number="INV-A")
        second = self.make_invoice(invoice_number="INV-B")
        PaymentAllocation.objects.create(
            payment=payment, invoice=first, amount=Decimal("400.00")
        )
        PaymentAllocation.objects.create(
            payment=payment, invoice=second, amount=Decimal("600.00")
        )
        self.assertEqual(payment.allocations.count(), 2)


class FinanceDeletionPolicyTests(FinanceFixtureMixin, TestCase):
    """SQL leaves every FK at NO ACTION; Django chooses per-edge behaviour.

    These tests pin the current behaviour so findings F-02 and F-03 are decided
    deliberately rather than discovered during the demonstration.
    """

    def test_student_with_payments_is_protected(self):
        self.make_payment()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.student.delete()

    def test_recording_user_is_protected(self):
        self.make_payment()
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.officer.delete()

    def test_allocated_invoice_is_protected(self):
        invoice = self.make_invoice()
        payment = self.make_payment()
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount=Decimal("100.00")
        )
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                invoice.delete()

    def test_booking_with_deposit_is_protected(self):
        # A booking free of agreements, so the deposit is the only protecting row.
        booking = Booking.objects.create(
            student=self.student,
            accommodation=self.room,
            start_date=date(2027, 9, 15),
            end_date=date(2028, 6, 15),
        )
        self.make_deposit(booking=booking)
        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                booking.delete()

    def test_deleting_invoice_cascades_to_lines(self):
        """Documents finding F-02: issued invoice lines are erased, not retained."""
        invoice = self.make_invoice()
        InvoiceLine.objects.create(
            invoice=invoice, label="Rent", amount=Decimal("250.00")
        )
        invoice.delete()
        self.assertEqual(InvoiceLine.objects.count(), 0)

    def test_deleting_deposit_cascades_to_deductions(self):
        """Documents finding F-03: the deduction ledger is erased with the deposit."""
        deposit = self.make_deposit(amount_received=Decimal("500.00"))
        DepositDeduction.objects.create(
            deposit=deposit, reason="Damage to desk", amount=Decimal("45.00")
        )
        deposit.delete()
        self.assertEqual(DepositDeduction.objects.count(), 0)


class MoneyPrecisionTests(FinanceFixtureMixin, TestCase):
    """SQL declares bare `decimal`; the approved mapping keeps numeric(10, 2)."""

    def test_decimal_amounts_round_trip_at_two_places(self):
        invoice = self.make_invoice()
        line = InvoiceLine.objects.create(
            invoice=invoice, label="Rent", amount=Decimal("1234.56")
        )
        line.refresh_from_db()
        self.assertEqual(line.amount, Decimal("1234.56"))
        self.assertIsInstance(line.amount, Decimal)

    def test_amounts_are_stored_to_the_declared_scale(self):
        payment = self.make_payment(amount=Decimal("99.999"))
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("100.00"))
