"""Schema reconciliation tests for the finance app (task P1-04).

These tests assert the database behaviour claimed in docs/schema-finance-operations.md.
They are Phase 1 tests: they exercise constraints, uniqueness and deletion policy only,
not invoice or payment workflows, which belong to P3-04.

Constraint violations are database-level, so each one is wrapped in its own
``transaction.atomic`` block to keep the surrounding test transaction usable.
Run on PostgreSQL, not SQLite, per docs/conventions.md.
"""

import re
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.agreements.models import (
    Agreement,
    AgreementStatus,
    BillingUnit,
    Inspection,
    InspectionItem,
    InspectionKind,
    ItemCondition,
)
from apps.bookings.models import Booking
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    Residence,
)
from apps.operations.models import AuditLog
from apps.students.services import register_student

from .models import (
    Deposit,
    DepositDeduction,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
)
from .services import (
    ZERO,
    allocate_payment,
    cancel_payment,
    deduct_from_deposit,
    deposit_deducted,
    deposit_held,
    generate_invoices,
    invoice_outstanding,
    invoice_total,
    outstanding_balance,
    payment_unapplied,
    record_deposit_receipt,
    refund_deposit,
)
from .forms import PaymentAllocationForm
from .views import invoices_with_totals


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

    _invoice_sequence = 0

    def make_invoice(self, **overrides):
        """Each call covers a distinct period.

        The live-period uniqueness constraint (finding F-07) means two invoices
        for one agreement cannot share a period, so the helper steps forward.
        """
        type(self)._invoice_sequence += 1
        offset = timedelta(days=30 * type(self)._invoice_sequence)
        values = {
            "agreement": self.agreement,
            "invoice_number": None,
            "period_start": date(2026, 9, 15) + offset,
            "period_end": date(2026, 10, 14) + offset,
            "due_date": date(2026, 9, 1) + offset,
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


# =========================================================================== #
# Task P2-04 — CRUD, permissions and filters
# =========================================================================== #


class FinanceViewFixtureMixin(FinanceFixtureMixin):
    """Adds the users and roles the finance pages are protected with."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # Seed through the real command rather than inventing names: if the roles
        # the views check ever drift from `seed_roles`, these lookups fail loudly.
        call_command("seed_roles")
        cls.finance_role = Role.objects.get(name="finance")
        cls.finance_officer = User.objects.create_user(
            email="finance_agent@example.com",
            password="StrongPass123!",
            role=cls.finance_role,
        )
        cls.officer_role = Role.objects.get(name="accommodation_officer")
        cls.accommodation_officer = User.objects.create_user(
            email="admissions@example.com",
            password="StrongPass123!",
            role=cls.officer_role,
        )

    def login_finance(self):
        self.client.force_login(self.finance_officer)

    def invoice_with_line(self, amount="500.00", **overrides):
        invoice = self.make_invoice(**overrides)
        InvoiceLine.objects.create(
            invoice=invoice, label="Rent", amount=Decimal(amount)
        )
        return invoice

    def make_rival_agreement(self, email="rival_student@example.com"):
        """A second student with their own booking and agreement."""
        rival = register_student(
            email=email,
            password="StrongPass123!",
            first_name="Priya",
            last_name="Shah",
        )
        booking = Booking.objects.create(
            student=rival,
            accommodation=self.room,
            start_date=date(2030, 9, 15),
            end_date=date(2031, 6, 15),
        )
        agreement = Agreement.objects.create(
            booking=booking,
            rent_amount=Decimal("250.00"),
            billing_unit=BillingUnit.WEEK,
        )
        return rival, booking, agreement


class FinanceReportTests(FinanceViewFixtureMixin, TestCase):
    def test_report_reconciles_invoice_payment_and_deposit_totals(self):
        unpaid = self.invoice_with_line("300.00", due_date=date(2026, 1, 1))
        paid = self.invoice_with_line("100.00", due_date=date(2026, 1, 1))
        unpaid.issued_at = timezone.now()
        unpaid.save(update_fields=["issued_at"])
        paid.issued_at = timezone.now()
        paid.save(update_fields=["issued_at"])
        cancelled = self.invoice_with_line(
            "900.00", due_date=date(2026, 1, 1), is_cancelled=True
        )
        payment = self.make_payment(amount=Decimal("120.00"))
        PaymentAllocation.objects.create(payment=payment, invoice=paid, amount="100.00")
        PaymentAllocation.objects.create(payment=payment, invoice=unpaid, amount="20.00")
        cancelled_payment = self.make_payment(
            amount=Decimal("50.00"), receipt_number="RCP-REPORT-CANCELLED"
        )
        cancelled_payment.cancelled_at = timezone.now()
        cancelled_payment.save(update_fields=["cancelled_at"])
        PaymentAllocation.objects.create(
            payment=cancelled_payment, invoice=unpaid, amount="50.00"
        )

        deposit = self.make_deposit(amount_required=Decimal("200.00"))
        deposit.amount_received = Decimal("200.00")
        deposit.save(update_fields=["amount_received"])
        DepositDeduction.objects.create(deposit=deposit, reason="Damage", amount="30.00")
        deposit.amount_refunded = Decimal("20.00")
        deposit.save(update_fields=["amount_refunded"])

        response = self.client.get(reverse("finance:report"))
        self.assertEqual(response.status_code, 302)  # anonymous users must sign in
        self.login_finance()
        response = self.client.get(reverse("finance:report"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["invoices"]["invoice_count"], 2)
        self.assertEqual(response.context["invoices"]["billed"], Decimal("400.00"))
        self.assertEqual(response.context["invoices"]["outstanding"], Decimal("280.00"))
        self.assertEqual(response.context["invoices"]["overdue_count"], 1)
        self.assertEqual(response.context["invoices"]["overdue_balance"], Decimal("280.00"))
        self.assertEqual(response.context["payments"]["received"], Decimal("120.00"))
        self.assertEqual(response.context["payments"]["allocated"], Decimal("120.00"))
        self.assertEqual(response.context["payments"]["unapplied"], Decimal("0.00"))
        self.assertEqual(response.context["deposits"]["held"], Decimal("150.00"))

    def test_draft_invoices_are_not_billed_or_overdue(self):
        draft = self.invoice_with_line("500.00", due_date=date(2020, 1, 1))
        issued = self.invoice_with_line("300.00", due_date=date(2020, 1, 1))
        issued.issued_at = timezone.now()
        issued.save(update_fields=["issued_at"])

        self.login_finance()
        response = self.client.get(
            reverse("finance:report"),
            {"as_of": "2026-12-21"},
        )

        self.assertIsNone(draft.issued_at)
        self.assertEqual(response.context["invoices"]["invoice_count"], 1)
        self.assertEqual(response.context["invoices"]["billed"], Decimal("300.00"))
        self.assertEqual(response.context["invoices"]["overdue_count"], 1)

    def test_report_as_of_date_is_used_for_overdue_totals(self):
        invoice = self.invoice_with_line("500.00", due_date=date(2026, 12, 15))
        invoice.issued_at = timezone.now()
        invoice.save(update_fields=["issued_at"])

        self.login_finance()
        before_due = self.client.get(
            reverse("finance:report"),
            {"as_of": "2026-12-14"},
        )
        after_due = self.client.get(
            reverse("finance:report"),
            {"as_of": "2026-12-16"},
        )

        self.assertEqual(before_due.context["invoices"]["overdue_count"], 0)
        self.assertEqual(after_due.context["invoices"]["overdue_count"], 1)
        self.assertContains(after_due, "2026-12-16")

    def test_finance_report_is_hidden_from_non_finance_staff(self):
        self.client.force_login(self.accommodation_officer)
        response = self.client.get(reverse("finance:report"))
        self.assertEqual(response.status_code, 403)


class FinanceReportPageTests(FinanceViewFixtureMixin, TestCase):
    """Rendering contract for the styled finance report (task FE-17)."""

    def issued_invoice(self, amount="300.00", **overrides):
        invoice = self.invoice_with_line(amount, **overrides)
        invoice.issued_at = timezone.now()
        invoice.save(update_fields=["issued_at"])
        return invoice

    def make_other_residence_invoice(self, amount="750.00", **overrides):
        """An issued invoice in a residence other than the fixture's.

        `make_rival_agreement` reuses `self.room`, so it cannot prove anything
        about a residence filter -- both invoices would land in the same one.
        """
        residence = Residence.objects.create(
            code="FIN2",
            name="Camden Court",
            address="9 Camden Road",
            borough="Camden",
            postcode="NW1 9AA",
        )
        building = Building.objects.create(residence=residence, name="Block C")
        floor = Floor.objects.create(building=building, floor_number=1)
        room = Accommodation.objects.create(
            code="FIN2-C-101",
            floor=floor,
            type=AccommodationType.objects.create(name="Ensuite", capacity=1),
            room_number="101",
            capacity=1,
        )
        other_student = register_student(
            email="camden_student@example.com",
            password="StrongPass123!",
            first_name="Mei",
            last_name="Zhou",
        )
        booking = Booking.objects.create(
            student=other_student,
            accommodation=room,
            start_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        agreement = Agreement.objects.create(
            booking=booking,
            rent_amount=Decimal("300.00"),
            billing_unit=BillingUnit.WEEK,
        )
        values = {
            "agreement": agreement,
            "invoice_number": None,
            "period_start": date(2026, 9, 15),
            "period_end": date(2026, 10, 14),
            "due_date": date(2026, 9, 1),
            "issued_at": timezone.now(),
        }
        values.update(overrides)
        invoice = Invoice.objects.create(**values)
        InvoiceLine.objects.create(
            invoice=invoice, label="Rent", amount=Decimal(amount)
        )
        return residence, invoice

    def test_every_designed_section_is_present(self):
        self.issued_invoice("300.00", due_date=date(2026, 1, 1))
        self.login_finance()

        response = self.client.get(reverse("finance:report"))

        self.assertEqual(response.status_code, 200)
        for heading in (
            "Finance Report",
            "Billing Breakdown",
            "Payment Allocation Breakdown",
            "Deposits Ledger",
            "Largest Student Balances",
            "Overdue Invoices",
        ):
            self.assertContains(response, heading)
        for label in (
            "Active invoices",
            "Total billed",
            "Outstanding",
            "Deposits held",
        ):
            self.assertContains(response, label)

    def test_bars_carry_a_palette_tone_and_a_one_decimal_share(self):
        """The design shows 76.5%, not 77% -- the width must keep its decimal."""
        invoice = self.issued_invoice("300.00", due_date=date(2026, 1, 1))
        payment = self.make_payment(amount=Decimal("100.00"))
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount="100.00"
        )
        self.login_finance()

        response = self.client.get(reverse("finance:report"), {"as_of": "2026-06-01"})

        collected, unpaid, overdue = response.context["billing_bars"]
        self.assertEqual(collected["label"], "Collected")
        self.assertEqual(collected["tone"], "gold")
        self.assertEqual(collected["percent"], 33.3)
        self.assertEqual(unpaid["label"], "Current unpaid")
        self.assertEqual(unpaid["tone"], "neutral")
        self.assertEqual(overdue["label"], "Overdue")
        self.assertEqual(overdue["tone"], "danger")
        self.assertEqual(overdue["percent"], 66.7)
        self.assertContains(response, "width: 33.3%")
        self.assertContains(response, "width: 66.7%")

    def test_empty_ledger_renders_zero_bars_instead_of_dividing_by_zero(self):
        self.login_finance()

        response = self.client.get(reverse("finance:report"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["percent"] for row in response.context["billing_bars"]],
            [0.0, 0.0, 0.0],
        )
        self.assertContains(response, "width: 0.0%")

    def test_a_share_can_never_exceed_its_own_track(self):
        """An over-allocated invoice makes `collected` exceed `billed`."""
        invoice = self.issued_invoice("100.00", due_date=date(2026, 1, 1))
        payment = self.make_payment(amount=Decimal("250.00"))
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount="250.00"
        )
        self.login_finance()

        response = self.client.get(reverse("finance:report"))

        collected = response.context["billing_bars"][0]
        self.assertEqual(collected["percent"], 100.0)

    def test_export_link_carries_the_active_filters(self):
        residence, _ = self.make_other_residence_invoice()
        self.login_finance()

        response = self.client.get(
            reverse("finance:report"),
            {"residence": residence.pk, "date_from": "2026-01-01"},
        )

        href = re.search(
            r'href="([^"]*invoices/export/csv/[^"]*)"', response.content.decode()
        )
        self.assertIsNotNone(href, "the Export CSV button is missing from the header")
        query = urlparse(href.group(1).replace("&amp;", "&")).query
        self.assertEqual(
            parse_qs(query),
            {"residence": [str(residence.pk)], "date_from": ["2026-01-01"]},
        )

    def test_csv_export_is_scoped_to_the_filtered_residence(self):
        self.issued_invoice("500.00", due_date=date(2026, 9, 1))
        residence, _ = self.make_other_residence_invoice("750.00")
        self.login_finance()

        everything = self.client.get(reverse("finance:invoice_export_csv"))
        scoped = self.client.get(
            reverse("finance:invoice_export_csv"), {"residence": residence.pk}
        )

        self.assertIn("500.00", everything.content.decode())
        self.assertIn("750.00", everything.content.decode())
        self.assertIn("750.00", scoped.content.decode())
        self.assertNotIn("500.00", scoped.content.decode())

    def test_csv_export_is_scoped_to_the_filtered_due_dates(self):
        self.issued_invoice("120.00", due_date=date(2026, 1, 15))
        self.issued_invoice("340.00", due_date=date(2026, 11, 20))
        self.login_finance()

        body = self.client.get(
            reverse("finance:invoice_export_csv"),
            {"date_from": "2026-06-01", "date_to": "2026-12-31"},
        ).content.decode()

        self.assertIn("340.00", body)
        self.assertNotIn("120.00", body)

    def test_overdue_card_lists_each_overdue_invoice_with_its_due_date(self):
        overdue = self.issued_invoice("280.00", due_date=date(2026, 1, 1))
        self.login_finance()

        response = self.client.get(reverse("finance:report"), {"as_of": "2026-06-01"})

        self.assertContains(response, "1 overdue")
        self.assertContains(response, "Due 01 Jan 2026")
        self.assertContains(
            response, reverse("finance:invoice_detail", args=[overdue.pk])
        )
        self.assertContains(response, "kpi-tile--danger")

    def test_overdue_tile_stays_neutral_when_nothing_is_overdue(self):
        self.issued_invoice("280.00", due_date=date(2027, 12, 1))
        self.login_finance()

        response = self.client.get(reverse("finance:report"), {"as_of": "2026-06-01"})

        self.assertNotContains(response, "kpi-tile--danger")
        self.assertContains(response, "Nothing overdue as at 01 Jun 2026")

    def test_residence_filter_explains_the_missing_payment_bars(self):
        residence, _ = self.make_other_residence_invoice()
        self.login_finance()

        response = self.client.get(
            reverse("finance:report"), {"residence": residence.pk}
        )

        self.assertEqual(response.context["payment_bars"], [])
        self.assertContains(response, "cannot be split by residence")

    def test_filter_caveats_appear_only_once_a_filter_is_applied(self):
        residence, _ = self.make_other_residence_invoice()
        self.login_finance()

        unfiltered = self.client.get(reverse("finance:report"))
        filtered = self.client.get(
            reverse("finance:report"), {"residence": residence.pk}
        )

        self.assertNotContains(unfiltered, "report-note")
        self.assertContains(filtered, "report-note")

    def test_invalid_dates_are_reported_on_the_page(self):
        self.login_finance()

        response = self.client.get(
            reverse("finance:report"),
            {"as_of": "nonsense", "date_from": "also-bad"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be read")
        self.assertContains(response, "have been ignored")

    def test_page_renders_no_stray_template_syntax(self):
        """A multi-line `{# #}` is not a comment in Django and leaks onto the page."""
        self.issued_invoice("300.00", due_date=date(2026, 1, 1))
        self.login_finance()

        html = self.client.get(reverse("finance:report")).content.decode()

        for token in ("{#", "#}", "{%", "%}"):
            self.assertNotIn(token, html)


class InvoiceCrudTests(FinanceViewFixtureMixin, TestCase):
    def test_create_invoice_generates_a_number_when_left_blank(self):
        self.login_finance()
        response = self.client.post(
            reverse("finance:invoice_create"),
            {
                "agreement": self.agreement.pk,
                "invoice_number": "",
                "period_start": "2026-09-15",
                "period_end": "2026-10-14",
                "due_date": "2026-09-15",
            },
        )
        invoice = Invoice.objects.latest("id")
        self.assertRedirects(
            response, reverse("finance:invoice_detail", args=[invoice.pk])
        )
        # Mitigation for F-01: never an empty string.
        self.assertTrue(invoice.invoice_number.startswith("INV-"))
        audit = AuditLog.objects.get(
            action="invoice_created",
            entity="finance.invoice",
            entity_id=invoice.pk,
        )
        self.assertEqual(audit.user, self.finance_officer)
        self.assertIsNotNone(audit.created_at)

    @patch("apps.finance.views.log_action", side_effect=RuntimeError("audit unavailable"))
    def test_invoice_creation_rolls_back_when_audit_write_fails(self, _log_action):
        self.login_finance()
        with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
            self.client.post(
                reverse("finance:invoice_create"),
                {
                    "agreement": self.agreement.pk,
                    "invoice_number": "INV-AUDIT-FAIL",
                    "period_start": "2026-09-15",
                    "period_end": "2026-10-14",
                    "due_date": "2026-09-15",
                },
            )
        self.assertFalse(Invoice.objects.filter(invoice_number="INV-AUDIT-FAIL").exists())

    def test_due_date_before_period_start_is_rejected(self):
        self.login_finance()
        response = self.client.post(
            reverse("finance:invoice_create"),
            {
                "agreement": self.agreement.pk,
                "invoice_number": "",
                "period_start": "2026-10-01",
                "period_end": "2026-10-31",
                "due_date": "2026-09-01",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "due date cannot be before")
        self.assertEqual(Invoice.objects.count(), 0)

    def test_add_and_remove_invoice_lines(self):
        self.login_finance()
        invoice = self.make_invoice()
        self.client.post(
            reverse("finance:invoice_add_line", args=[invoice.pk]),
            {"label": "Rent", "amount": "250.00"},
        )
        line = invoice.lines.get()
        self.assertEqual(line.amount, Decimal("250.00"))

        self.client.post(
            reverse("finance:invoice_remove_line", args=[invoice.pk, line.pk])
        )
        self.assertEqual(invoice.lines.count(), 0)

    def test_issued_invoice_can_no_longer_be_edited(self):
        self.login_finance()
        invoice = self.invoice_with_line()
        self.client.post(reverse("finance:invoice_issue", args=[invoice.pk]))
        invoice.refresh_from_db()
        self.assertIsNotNone(invoice.issued_at)

        response = self.client.post(
            reverse("finance:invoice_add_line", args=[invoice.pk]),
            {"label": "Late fee", "amount": "25.00"},
            follow=True,
        )
        self.assertContains(response, "cannot be edited")
        self.assertEqual(invoice.lines.count(), 1)

    def test_invoice_without_lines_cannot_be_issued(self):
        self.login_finance()
        invoice = self.make_invoice()
        response = self.client.post(
            reverse("finance:invoice_issue", args=[invoice.pk]), follow=True
        )
        self.assertContains(response, "at least one line")
        invoice.refresh_from_db()
        self.assertIsNone(invoice.issued_at)

    def test_cancelling_an_invoice_keeps_it_and_its_lines(self):
        """Acceptance criterion: financial history is preserved, not deleted."""
        self.login_finance()
        invoice = self.invoice_with_line()
        self.client.post(reverse("finance:invoice_cancel", args=[invoice.pk]))
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_cancelled)
        self.assertEqual(invoice.lines.count(), 1)
        self.assertEqual(Invoice.objects.count(), 1)


class InvoiceFilterTests(FinanceViewFixtureMixin, TestCase):
    def test_cancelled_invoice_has_zero_annotated_outstanding_balance(self):
        cancelled = self.invoice_with_line(invoice_number="INV-CANCELLED")
        cancelled.is_cancelled = True
        cancelled.save(update_fields=["is_cancelled"])

        row = invoices_with_totals().get(pk=cancelled.pk)
        self.assertEqual(row.balance, Decimal("0.00"))

    def test_state_filters_partition_the_list(self):
        self.login_finance()
        today = timezone.localdate()
        unpaid = self.invoice_with_line(invoice_number="INV-UNPAID")
        overdue = self.invoice_with_line(
            invoice_number="INV-OVERDUE", due_date=today - timedelta(days=5)
        )
        overdue.issued_at = timezone.now()
        overdue.save(update_fields=["issued_at"])
        cancelled = self.invoice_with_line(invoice_number="INV-CANCELLED")
        cancelled.is_cancelled = True
        cancelled.save(update_fields=["is_cancelled"])

        paid = self.invoice_with_line(invoice_number="INV-PAID")
        payment = self.make_payment(receipt_number="RCP-PAID")
        PaymentAllocation.objects.create(
            payment=payment, invoice=paid, amount=Decimal("500.00")
        )

        url = reverse("finance:invoice_list")
        paid_page = self.client.get(url, {"state": "paid"})
        self.assertContains(paid_page, "INV-PAID")
        self.assertNotContains(paid_page, "INV-UNPAID")

        overdue_page = self.client.get(url, {"state": "overdue"})
        self.assertContains(overdue_page, "INV-OVERDUE")
        self.assertNotContains(overdue_page, "INV-PAID")

        cancelled_page = self.client.get(url, {"state": "cancelled"})
        self.assertContains(cancelled_page, "INV-CANCELLED")
        self.assertNotContains(cancelled_page, "INV-UNPAID")

        self.assertContains(self.client.get(url, {"state": "unpaid"}), "INV-UNPAID")

    def test_search_matches_invoice_number_and_student(self):
        self.login_finance()
        self.invoice_with_line(invoice_number="INV-SEARCHME")
        url = reverse("finance:invoice_list")

        self.assertContains(self.client.get(url, {"q": "SEARCHME"}), "INV-SEARCHME")
        self.assertContains(self.client.get(url, {"q": "Nadia"}), "INV-SEARCHME")
        self.assertNotContains(self.client.get(url, {"q": "nobody"}), "INV-SEARCHME")

    def test_residence_filter_excludes_other_residences(self):
        self.login_finance()
        self.invoice_with_line(invoice_number="INV-SOUTHWARK")
        other = Residence.objects.create(
            code="FIN2",
            name="Camden Lock",
            address="4 Camden Road",
            borough="Camden",
            postcode="NW1 2AA",
        )
        url = reverse("finance:invoice_list")
        self.assertNotContains(
            self.client.get(url, {"residence": other.pk}), "INV-SOUTHWARK"
        )

    def test_cancelled_payments_do_not_reduce_the_balance(self):
        """Provisional reading of finding F-05, pending the lead's decision."""
        self.login_finance()
        invoice = self.invoice_with_line(invoice_number="INV-F05")
        payment = self.make_payment(receipt_number="RCP-F05")
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount=Decimal("500.00")
        )
        payment.cancelled_at = timezone.now()
        payment.save(update_fields=["cancelled_at"])

        page = self.client.get(reverse("finance:invoice_list"), {"state": "unpaid"})
        self.assertContains(page, "INV-F05")


class PaymentCrudTests(FinanceViewFixtureMixin, TestCase):
    def test_recording_a_payment_stamps_the_logged_in_agent(self):
        self.login_finance()
        self.client.post(
            reverse("finance:payment_create"),
            {
                "student": self.student.pk,
                "paid_on": "2026-09-01",
                "amount": "750.00",
                "method": "bank_transfer",
                "reference": "TRX-1",
                "receipt_number": "",
            },
        )
        payment = Payment.objects.latest("id")
        self.assertEqual(payment.recorded_by, self.finance_officer)
        self.assertTrue(payment.receipt_number.startswith("RCP-"))

    def test_amount_with_excess_precision_is_rejected_by_the_form(self):
        """The database silently quantizes; the form must not (see MoneyPrecisionTests)."""
        self.login_finance()
        response = self.client.post(
            reverse("finance:payment_create"),
            {
                "student": self.student.pk,
                "paid_on": "2026-09-01",
                "amount": "99.999",
                "method": "cash",
                "receipt_number": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Payment.objects.count(), 0)

    def test_allocation_cannot_exceed_the_invoice_outstanding(self):
        self.login_finance()
        invoice = self.invoice_with_line(amount="300.00")
        payment = self.make_payment(amount=Decimal("1000.00"))
        response = self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": invoice.pk, "amount": "400.00"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "still outstanding")
        self.assertEqual(payment.allocations.count(), 0)

    def test_allocation_cannot_exceed_the_unapplied_payment(self):
        self.login_finance()
        first = self.invoice_with_line(invoice_number="INV-A", amount="500.00")
        second = self.invoice_with_line(invoice_number="INV-B", amount="500.00")
        payment = self.make_payment(amount=Decimal("600.00"))

        self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": first.pk, "amount": "500.00"},
        )
        response = self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": second.pk, "amount": "500.00"},
        )
        self.assertContains(response, "remains unapplied")
        self.assertEqual(payment.allocations.count(), 1)

    def test_partial_allocation_is_accepted(self):
        self.login_finance()
        invoice = self.invoice_with_line(amount="500.00")
        payment = self.make_payment(amount=Decimal("200.00"))
        self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": invoice.pk, "amount": "200.00"},
        )
        self.assertEqual(payment.allocations.get().amount, Decimal("200.00"))

    def test_cancelling_a_payment_requires_a_reason_and_keeps_the_record(self):
        self.login_finance()
        payment = self.make_payment()
        url = reverse("finance:payment_cancel", args=[payment.pk])

        self.assertEqual(self.client.post(url, {"cancel_reason": ""}).status_code, 200)
        payment.refresh_from_db()
        self.assertIsNone(payment.cancelled_at)

        self.client.post(url, {"cancel_reason": "Bank reversal"})
        payment.refresh_from_db()
        self.assertIsNotNone(payment.cancelled_at)
        self.assertEqual(payment.cancel_reason, "Bank reversal")
        self.assertEqual(Payment.objects.count(), 1)

    def test_cancelled_payment_cannot_be_allocated(self):
        self.login_finance()
        invoice = self.invoice_with_line()
        payment = self.make_payment()
        payment.cancelled_at = timezone.now()
        payment.save(update_fields=["cancelled_at"])

        response = self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": invoice.pk, "amount": "100.00"},
            follow=True,
        )
        self.assertContains(response, "cancelled payment cannot be allocated")
        self.assertEqual(payment.allocations.count(), 0)


class CrossStudentAllocationTests(FinanceViewFixtureMixin, TestCase):
    """Money may only be applied to the account it was received for.

    Raised in review of the P2-04 PR: the amount checks alone are not enough,
    because they never compare the invoice's student with the payment's student.
    Both forms reached the related records through unscoped querysets.
    """

    def test_payment_cannot_be_allocated_to_another_students_invoice(self):
        self.login_finance()
        _, _, rival_agreement = self.make_rival_agreement()
        foreign_invoice = self.invoice_with_line(
            invoice_number="INV-FOREIGN", agreement=rival_agreement
        )
        payment = self.make_payment(amount=Decimal("500.00"))

        response = self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": foreign_invoice.pk, "amount": "100.00"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payment.allocations.count(), 0)

    def test_payment_is_still_allocatable_to_its_own_students_invoice(self):
        """Guards against over-correcting the scope."""
        self.login_finance()
        self.make_rival_agreement()
        own_invoice = self.invoice_with_line(invoice_number="INV-OWN")
        payment = self.make_payment(amount=Decimal("500.00"))

        self.client.post(
            reverse("finance:payment_allocate", args=[payment.pk]),
            {"invoice": own_invoice.pk, "amount": "100.00"},
        )
        self.assertEqual(payment.allocations.get().invoice, own_invoice)

    def test_deduction_cannot_cite_another_students_invoice(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        _, _, rival_agreement = self.make_rival_agreement()
        foreign_invoice = self.invoice_with_line(
            invoice_number="INV-FOREIGN-2", agreement=rival_agreement
        )

        self.client.post(
            reverse("finance:deposit_add_deduction", args=[deposit.pk]),
            {
                "reason": "Arrears",
                "amount": "50.00",
                "invoice": foreign_invoice.pk,
                "inspection_item": "",
            },
        )
        self.assertEqual(deposit.deductions.count(), 0)

    def test_deduction_cannot_cite_an_inspection_item_from_another_booking(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        _, rival_booking, _ = self.make_rival_agreement()
        inspection = Inspection.objects.create(
            booking=rival_booking, kind=InspectionKind.CHECK_OUT
        )
        foreign_item = InspectionItem.objects.create(
            inspection=inspection,
            item_name="Desk",
            item_condition=ItemCondition.DAMAGED,
        )

        self.client.post(
            reverse("finance:deposit_add_deduction", args=[deposit.pk]),
            {
                "reason": "Damage",
                "amount": "50.00",
                "invoice": "",
                "inspection_item": foreign_item.pk,
            },
        )
        self.assertEqual(deposit.deductions.count(), 0)

    def test_deduction_may_cite_the_students_own_invoice(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        own_invoice = self.invoice_with_line(invoice_number="INV-OWN-2")

        self.client.post(
            reverse("finance:deposit_add_deduction", args=[deposit.pk]),
            {
                "reason": "Arrears",
                "amount": "50.00",
                "invoice": own_invoice.pk,
                "inspection_item": "",
            },
        )
        self.assertEqual(deposit.deductions.get().invoice, own_invoice)


class DepositCrudTests(FinanceViewFixtureMixin, TestCase):
    def test_required_amount_is_read_from_the_accepted_agreement(self):
        self.login_finance()
        self.agreement.status = AgreementStatus.ACCEPTED
        self.agreement.deposit_amount = Decimal("725.00")
        self.agreement.save(update_fields=["status", "deposit_amount"])

        response = self.client.post(
            reverse("finance:deposit_create"),
            {
                "booking": self.booking.pk,
                "amount_received": "",
                "received_on": "",
                "amount_refunded": "",
                "refunded_on": "",
                # A stale/tampered amount is not a form field and cannot override
                # the accepted agreement snapshot.
                "amount_required": "1.00",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.booking.deposit.amount_required, Decimal("725.00"))

    def test_deposit_cannot_be_created_without_an_accepted_agreement(self):
        self.login_finance()
        response = self.client.post(
            reverse("finance:deposit_create"),
            {"booking": self.booking.pk},
        )
        self.assertContains(response, "accepted agreement is required")
        self.assertFalse(Deposit.objects.filter(booking=self.booking).exists())

    def test_deposit_detail_remaining_held_subtracts_a_refund(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        deduct_from_deposit(
            deposit,
            reason="Damage",
            amount=Decimal("120.00"),
            actor=self.finance_officer,
        )
        refund_deposit(
            deposit,
            amount=Decimal("380.00"),
            refunded_on=date(2027, 6, 20),
            actor=self.finance_officer,
        )

        response = self.client.get(
            reverse("finance:deposit_detail", args=[deposit.pk])
        )
        self.assertContains(response, "<strong>0.00</strong>")

    def test_deduction_cannot_exceed_the_amount_held(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        response = self.client.post(
            reverse("finance:deposit_add_deduction", args=[deposit.pk]),
            {"reason": "Broken door", "amount": "600.00"},
        )
        self.assertContains(response, "would exceed")
        self.assertEqual(deposit.deductions.count(), 0)

    def test_deduction_requires_the_deposit_to_be_received(self):
        self.login_finance()
        deposit = self.make_deposit()
        response = self.client.post(
            reverse("finance:deposit_add_deduction", args=[deposit.pk]),
            {"reason": "Broken door", "amount": "50.00"},
        )
        self.assertContains(response, "before deducting")
        self.assertEqual(deposit.deductions.count(), 0)

    def test_refund_cannot_exceed_the_amount_held(self):
        """Refunds go through their own endpoint; the edit form cannot set them."""
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        response = self.client.post(
            reverse("finance:deposit_refund", args=[deposit.pk]),
            {"amount": "600.00", "refunded_on": "2027-06-20"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "must return the whole")
        deposit.refresh_from_db()
        self.assertIsNone(deposit.amount_refunded)

    def test_refund_of_the_held_amount_is_accepted(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        self.client.post(
            reverse("finance:deposit_refund", args=[deposit.pk]),
            {"amount": "500.00", "refunded_on": "2027-06-20"},
        )
        deposit.refresh_from_db()
        self.assertEqual(deposit.amount_refunded, Decimal("500.00"))

    def test_valid_deduction_is_recorded(self):
        self.login_finance()
        deposit = self.make_deposit(
            amount_received=Decimal("500.00"), received_on=date(2026, 9, 1)
        )
        self.client.post(
            reverse("finance:deposit_add_deduction", args=[deposit.pk]),
            {"reason": "Cleaning", "amount": "80.00"},
        )
        self.assertEqual(deposit.deductions.get().amount, Decimal("80.00"))


class FinancePermissionTests(FinanceViewFixtureMixin, TestCase):
    STAFF_URL_NAMES = (
        "finance:invoice_list",
        "finance:invoice_create",
        "finance:payment_list",
        "finance:payment_create",
        "finance:deposit_list",
        "finance:deposit_create",
    )

    def test_anonymous_users_are_redirected_to_login(self):
        for name in self.STAFF_URL_NAMES:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login", response.url)

    def test_students_cannot_reach_finance_pages(self):
        self.client.force_login(self.student.user)
        for name in self.STAFF_URL_NAMES:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_accommodation_officers_cannot_reach_finance_pages(self):
        """Role separation: admissions staff have no access to financial data."""
        self.client.force_login(self.accommodation_officer)
        for name in self.STAFF_URL_NAMES:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_finance_officer_reaches_every_finance_page(self):
        self.login_finance()
        for name in self.STAFF_URL_NAMES:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_finance_staff_cannot_use_the_student_pages(self):
        self.login_finance()
        self.assertEqual(
            self.client.get(reverse("finance:my_invoices")).status_code, 403
        )

    def test_finance_admin_is_role_scoped_and_read_only(self):
        invoice_admin = admin.site._registry[Invoice]
        request = RequestFactory().get("/admin/finance/invoice/")
        request.user = self.accommodation_officer
        self.assertFalse(invoice_admin.has_module_permission(request))
        request.user = self.finance_officer
        self.assertTrue(invoice_admin.has_module_permission(request))
        self.assertFalse(invoice_admin.has_add_permission(request))
        self.assertFalse(invoice_admin.has_change_permission(request))
        self.assertFalse(invoice_admin.has_delete_permission(request))

    def test_students_only_see_their_own_invoices(self):
        other = register_student(
            email="other_finance_student@example.com",
            password="StrongPass123!",
            first_name="Priya",
            last_name="Shah",
        )
        other_booking = Booking.objects.create(
            student=other,
            accommodation=self.room,
            start_date=date(2028, 9, 15),
            end_date=date(2029, 6, 15),
        )
        other_agreement = Agreement.objects.create(
            booking=other_booking,
            rent_amount=Decimal("250.00"),
            billing_unit=BillingUnit.WEEK,
        )
        self.invoice_with_line(invoice_number="INV-MINE")
        self.invoice_with_line(
            invoice_number="INV-THEIRS", agreement=other_agreement
        )

        self.client.force_login(self.student.user)
        page = self.client.get(reverse("finance:my_invoices"))
        self.assertContains(page, "INV-MINE")
        self.assertNotContains(page, "INV-THEIRS")

    def test_cancelled_invoices_are_hidden_from_the_student(self):
        invoice = self.invoice_with_line(invoice_number="INV-HIDDEN")
        invoice.is_cancelled = True
        invoice.save(update_fields=["is_cancelled"])

        self.client.force_login(self.student.user)
        self.assertNotContains(
            self.client.get(reverse("finance:my_invoices")), "INV-HIDDEN"
        )


class InvoiceDetailPageTests(FinanceViewFixtureMixin, TestCase):
    """Task FE-16: draft vs issued states, the record card, and cancelling."""

    def detail(self, invoice):
        return self.client.get(reverse("finance:invoice_detail", args=[invoice.pk]))

    def test_draft_shows_line_editing_controls(self):
        invoice = self.invoice_with_line("300.00")
        self.login_finance()
        response = self.detail(invoice)

        self.assertTrue(response.context["editable"])
        self.assertContains(response, "Draft")
        self.assertContains(response, "Add a line")
        self.assertContains(response, "Issue invoice")
        self.assertContains(
            response, reverse("finance:invoice_add_line", args=[invoice.pk])
        )

    def test_issued_invoice_is_locked_and_hides_editing(self):
        invoice = self.invoice_with_line("300.00")
        invoice.issued_at = timezone.now()
        invoice.save(update_fields=["issued_at"])

        self.login_finance()
        response = self.detail(invoice)

        self.assertFalse(response.context["editable"])
        self.assertContains(response, "Issued invoices are locked for audit integrity.")
        self.assertNotContains(response, "Add a line")
        self.assertNotContains(
            response, reverse("finance:invoice_add_line", args=[invoice.pk])
        )

    def test_record_card_shows_the_residence_and_billing_period(self):
        invoice = self.invoice_with_line("300.00")
        self.login_finance()
        response = self.detail(invoice)

        residence = self.room.floor.building.residence
        self.assertContains(response, residence.name)
        self.assertContains(response, self.room.code)
        self.assertContains(response, invoice.period_start.strftime("%d %b %Y"))

    def test_allocated_payment_is_listed_with_its_receipt_and_status(self):
        invoice = self.invoice_with_line("300.00")
        payment = self.make_payment(
            amount=Decimal("120.00"), receipt_number="RCP-DETAIL-1"
        )
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount="120.00"
        )

        self.login_finance()
        response = self.detail(invoice)

        self.assertContains(response, "RCP-DETAIL-1")
        self.assertContains(response, "Active")
        self.assertContains(response, payment.paid_on.strftime("%d %b %Y"))

    def test_cancelling_keeps_the_invoice_and_marks_it_cancelled(self):
        invoice = self.invoice_with_line("300.00")
        self.login_finance()
        self.client.post(reverse("finance:invoice_cancel", args=[invoice.pk]))

        invoice.refresh_from_db()
        self.assertTrue(invoice.is_cancelled)

        response = self.detail(invoice)
        self.assertContains(response, "Cancelled")
        self.assertNotContains(response, "Cancel invoice")

    def test_students_cannot_open_the_staff_invoice_detail(self):
        invoice = self.invoice_with_line("300.00")
        self.client.force_login(self.student.user)
        self.assertEqual(self.detail(invoice).status_code, 403)

    def test_page_renders_no_stray_template_syntax(self):
        invoice = self.invoice_with_line("300.00")
        self.login_finance()
        html = self.detail(invoice).content.decode()
        for token in ("{#", "#}", "{%", "%}"):
            self.assertNotIn(token, html)


class StudentInvoiceSummaryTests(FinanceViewFixtureMixin, TestCase):
    """Task FE-15: the summary strip, the overdue badge, and PDF access."""

    def make_other_student(self):
        other = register_student(
            email="fe15_other@example.com",
            password="StrongPass123!",
            first_name="Priya",
            last_name="Shah",
        )
        booking = Booking.objects.create(
            student=other,
            accommodation=self.room,
            start_date=date(2028, 9, 15),
            end_date=date(2029, 6, 15),
        )
        agreement = Agreement.objects.create(
            booking=booking,
            rent_amount=Decimal("250.00"),
            billing_unit=BillingUnit.WEEK,
        )
        return other, agreement

    def test_summary_counts_only_the_signed_in_students_invoices(self):
        _, other_agreement = self.make_other_student()
        mine_paid = self.invoice_with_line("300.00", due_date=date(2026, 11, 1))
        mine_open = self.invoice_with_line("500.00", due_date=date(2027, 3, 1))
        payment = self.make_payment(amount=Decimal("300.00"))
        PaymentAllocation.objects.create(
            payment=payment, invoice=mine_paid, amount="300.00"
        )
        # A much larger invoice belonging to somebody else.
        self.invoice_with_line("9000.00", agreement=other_agreement)

        self.client.force_login(self.student.user)
        context = self.client.get(reverse("finance:my_invoices")).context

        self.assertEqual(context["outstanding"], Decimal("500.00"))
        self.assertEqual(context["paid_to_date"], Decimal("300.00"))
        self.assertEqual(context["next_due"].pk, mine_open.pk)

    def test_next_due_is_the_earliest_unsettled_invoice(self):
        settled = self.invoice_with_line("200.00", due_date=date(2026, 10, 1))
        later = self.invoice_with_line("400.00", due_date=date(2027, 5, 1))
        payment = self.make_payment(amount=Decimal("200.00"))
        PaymentAllocation.objects.create(
            payment=payment, invoice=settled, amount="200.00"
        )

        self.client.force_login(self.student.user)
        context = self.client.get(reverse("finance:my_invoices")).context

        # `settled` is due first but is fully paid, so it is not "next due".
        self.assertEqual(context["next_due"].pk, later.pk)

    def test_next_due_is_none_when_nothing_is_owed(self):
        invoice = self.invoice_with_line("150.00")
        payment = self.make_payment(amount=Decimal("150.00"))
        PaymentAllocation.objects.create(
            payment=payment, invoice=invoice, amount="150.00"
        )

        self.client.force_login(self.student.user)
        context = self.client.get(reverse("finance:my_invoices")).context

        self.assertIsNone(context["next_due"])
        self.assertEqual(context["outstanding"], Decimal("0.00"))

    def test_overdue_badge_follows_the_balance_and_due_date(self):
        overdue = self.invoice_with_line(
            "250.00", invoice_number="INV-OVERDUE", due_date=date(2026, 1, 1)
        )
        self.invoice_with_line(
            "250.00", invoice_number="INV-FUTURE", due_date=date(2099, 1, 1)
        )
        self.client.force_login(self.student.user)
        self.assertContains(
            self.client.get(reverse("finance:my_invoices")), "Overdue"
        )

        # Settling it must withdraw the badge even though the date has passed.
        payment = self.make_payment(amount=Decimal("250.00"))
        PaymentAllocation.objects.create(
            payment=payment, invoice=overdue, amount="250.00"
        )
        self.assertNotContains(
            self.client.get(reverse("finance:my_invoices")), "Overdue"
        )

    def test_page_renders_no_stray_template_syntax(self):
        """A multi-line `{# #}` is not a comment in Django and leaks onto the page."""
        self.invoice_with_line("360.00")
        self.client.force_login(self.student.user)
        html = self.client.get(reverse("finance:my_invoices")).content.decode()
        for token in ("{#", "#}", "{%", "%}"):
            self.assertNotIn(token, html)

    def test_student_can_download_their_own_invoice_pdf(self):
        invoice = self.invoice_with_line("120.00")
        self.client.force_login(self.student.user)
        response = self.client.get(
            reverse("finance:invoice_pdf", args=[invoice.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF-"))

    def test_student_cannot_download_another_students_invoice_pdf(self):
        other_student, other_agreement = self.make_other_student()
        theirs = self.invoice_with_line("400.00", agreement=other_agreement)

        self.client.force_login(self.student.user)
        self.assertEqual(
            self.client.get(
                reverse("finance:invoice_pdf", args=[theirs.pk])
            ).status_code,
            403,
        )


# =========================================================================== #
# Task P3-04 — invoice, allocation, balance and deposit workflows
# =========================================================================== #


class BillingScheduleTests(FinanceViewFixtureMixin, TestCase):
    """The booking runs 2026-09-15 to 2027-06-15, half-open, at 250.00/week."""

    def test_weekly_schedule_tiles_the_stay_without_gaps_or_overlap(self):
        invoices = generate_invoices(
            self.agreement, through_date=date(2026, 10, 15), actor=self.finance_officer
        )
        periods = [(i.period_start, i.period_end) for i in invoices]

        self.assertEqual(periods[0], (date(2026, 9, 15), date(2026, 9, 21)))
        self.assertEqual(periods[1], (date(2026, 9, 22), date(2026, 9, 28)))
        for earlier, later in zip(periods, periods[1:]):
            self.assertEqual(later[0] - earlier[1], timedelta(days=1))

    def test_rent_is_due_at_the_start_of_the_period_it_covers(self):
        invoice = generate_invoices(
            self.agreement, through_date=date(2026, 9, 15), actor=self.finance_officer
        )[0]
        self.assertEqual(invoice.due_date, invoice.period_start)

    def test_a_whole_period_is_charged_at_the_agreement_rate(self):
        invoice = generate_invoices(
            self.agreement, through_date=date(2026, 9, 15), actor=self.finance_officer
        )[0]
        self.assertEqual(invoice_total(invoice), Decimal("250.00"))

    def test_a_short_final_period_is_pro_rated_by_days(self):
        booking = Booking.objects.create(
            student=self.student,
            accommodation=self.room,
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 11),  # ten days: one week plus three
        )
        agreement = Agreement.objects.create(
            booking=booking,
            rent_amount=Decimal("70.00"),
            billing_unit=BillingUnit.WEEK,
        )
        invoices = generate_invoices(
            agreement, through_date=date(2030, 2, 1), actor=self.finance_officer
        )

        self.assertEqual(len(invoices), 2)
        self.assertEqual(invoice_total(invoices[0]), Decimal("70.00"))
        # 3 of 7 days at 70.00 => 30.00
        self.assertEqual(invoice_total(invoices[1]), Decimal("30.00"))
        self.assertEqual(invoices[1].period_end, date(2030, 1, 10))

    def test_monthly_billing_handles_short_months(self):
        booking = Booking.objects.create(
            student=self.student,
            accommodation=self.room,
            start_date=date(2030, 1, 31),
            end_date=date(2030, 5, 1),
        )
        agreement = Agreement.objects.create(
            booking=booking,
            rent_amount=Decimal("1000.00"),
            billing_unit=BillingUnit.MONTH,
        )
        starts = [
            i.period_start
            for i in generate_invoices(
                agreement, through_date=date(2030, 5, 1), actor=self.finance_officer
            )
        ]
        # 31 Jan has no 31 Feb; the period starts clamp to the month end.
        self.assertEqual(starts[0], date(2030, 1, 31))
        self.assertEqual(starts[1], date(2030, 2, 28))
        self.assertEqual(starts[2], date(2030, 3, 28))

    def test_pro_rated_amounts_are_rounded_to_two_places(self):
        booking = Booking.objects.create(
            student=self.student,
            accommodation=self.room,
            start_date=date(2031, 1, 1),
            end_date=date(2031, 1, 9),  # one week plus one day
        )
        agreement = Agreement.objects.create(
            booking=booking,
            rent_amount=Decimal("100.00"),
            billing_unit=BillingUnit.WEEK,
        )
        invoices = generate_invoices(
            agreement, through_date=date(2031, 2, 1), actor=self.finance_officer
        )
        # 1/7 of 100.00 is 14.2857...; stored to the penny, rounded half up.
        self.assertEqual(invoice_total(invoices[1]), Decimal("14.29"))
        self.assertEqual(invoices[1].lines.get().amount.as_tuple().exponent, -2)


class InvoiceIdempotencyTests(FinanceViewFixtureMixin, TestCase):
    """Finding F-07: repeated generation must not duplicate a period."""

    def test_generating_twice_creates_nothing_the_second_time(self):
        first = generate_invoices(
            self.agreement, through_date=date(2026, 10, 15), actor=self.finance_officer
        )
        second = generate_invoices(
            self.agreement, through_date=date(2026, 10, 15), actor=self.finance_officer
        )
        self.assertTrue(first)
        self.assertEqual(second, [])
        self.assertEqual(Invoice.objects.count(), len(first))

    def test_extending_the_through_date_adds_only_the_new_periods(self):
        first = generate_invoices(
            self.agreement, through_date=date(2026, 9, 22), actor=self.finance_officer
        )
        second = generate_invoices(
            self.agreement, through_date=date(2026, 10, 6), actor=self.finance_officer
        )
        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)
        starts = [i.period_start for i in second]
        self.assertNotIn(first[0].period_start, starts)

    def test_the_database_refuses_a_duplicate_live_period(self):
        invoice = generate_invoices(
            self.agreement, through_date=date(2026, 9, 15), actor=self.finance_officer
        )[0]
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Invoice.objects.create(
                    agreement=self.agreement,
                    invoice_number="INV-CLASH",
                    period_start=invoice.period_start,
                    period_end=invoice.period_end,
                    due_date=invoice.due_date,
                )

    def test_a_cancelled_period_can_be_regenerated(self):
        invoice = generate_invoices(
            self.agreement, through_date=date(2026, 9, 15), actor=self.finance_officer
        )[0]
        invoice.is_cancelled = True
        invoice.save(update_fields=["is_cancelled"])

        again = generate_invoices(
            self.agreement, through_date=date(2026, 9, 15), actor=self.finance_officer
        )
        self.assertEqual(len(again), 1)
        self.assertNotEqual(again[0].pk, invoice.pk)


class AllocationServiceTests(FinanceViewFixtureMixin, TestCase):
    def setUp(self):
        self.invoices = generate_invoices(
            self.agreement, through_date=date(2026, 10, 6), actor=self.finance_officer
        )

    def test_partial_allocation_leaves_both_sides_consistent(self):
        invoice = self.invoices[0]
        payment = self.make_payment(amount=Decimal("100.00"))
        allocate_payment(payment, {invoice: Decimal("100.00")}, actor=self.finance_officer)

        self.assertEqual(invoice_outstanding(invoice), Decimal("150.00"))
        self.assertEqual(payment_unapplied(payment), ZERO)

    def test_one_payment_spreads_across_several_invoices(self):
        payment = self.make_payment(amount=Decimal("400.00"))
        allocate_payment(
            payment,
            {self.invoices[0]: Decimal("250.00"), self.invoices[1]: Decimal("150.00")},
            actor=self.finance_officer,
        )
        self.assertEqual(invoice_outstanding(self.invoices[0]), ZERO)
        self.assertEqual(invoice_outstanding(self.invoices[1]), Decimal("100.00"))
        self.assertEqual(payment_unapplied(payment), ZERO)

    def test_overpaying_an_invoice_is_refused(self):
        payment = self.make_payment(amount=Decimal("1000.00"))
        with self.assertRaises(ValidationError):
            allocate_payment(
                payment, {self.invoices[0]: Decimal("300.00")}, actor=self.finance_officer
            )
        self.assertEqual(payment.allocations.count(), 0)

    def test_allocating_more_than_the_payment_is_refused(self):
        payment = self.make_payment(amount=Decimal("300.00"))
        with self.assertRaises(ValidationError):
            allocate_payment(
                payment,
                {
                    self.invoices[0]: Decimal("250.00"),
                    self.invoices[1]: Decimal("250.00"),
                },
                actor=self.finance_officer,
            )
        self.assertEqual(payment.allocations.count(), 0)

    def test_a_rejected_multi_invoice_allocation_writes_nothing(self):
        """Rollback: the valid half of a bad request must not survive."""
        payment = self.make_payment(amount=Decimal("1000.00"))
        with self.assertRaises(ValidationError):
            allocate_payment(
                payment,
                {
                    self.invoices[0]: Decimal("250.00"),  # fine on its own
                    self.invoices[1]: Decimal("999.00"),  # exceeds the invoice
                },
                actor=self.finance_officer,
            )
        self.assertEqual(PaymentAllocation.objects.count(), 0)
        self.assertEqual(invoice_outstanding(self.invoices[0]), Decimal("250.00"))

    def test_allocation_to_another_students_invoice_is_refused(self):
        _, _, rival_agreement = self.make_rival_agreement()
        foreign = generate_invoices(
            rival_agreement, through_date=date(2030, 9, 20), actor=self.finance_officer
        )[0]
        payment = self.make_payment(amount=Decimal("500.00"))

        with self.assertRaises(ValidationError):
            allocate_payment(payment, {foreign: Decimal("50.00")}, actor=self.finance_officer)
        self.assertEqual(payment.allocations.count(), 0)

    def test_a_cancelled_invoice_cannot_be_paid(self):
        invoice = self.invoices[0]
        invoice.is_cancelled = True
        invoice.save(update_fields=["is_cancelled"])
        payment = self.make_payment(amount=Decimal("250.00"))

        with self.assertRaises(ValidationError):
            allocate_payment(payment, {invoice: Decimal("250.00")}, actor=self.finance_officer)

    def test_the_same_invoice_cannot_appear_twice_in_one_request(self):
        payment = self.make_payment(amount=Decimal("500.00"))
        with self.assertRaises(ValidationError):
            allocate_payment(
                payment,
                [(self.invoices[0], Decimal("100.00")), (self.invoices[0], Decimal("50.00"))],
                actor=self.finance_officer,
            )
        self.assertEqual(payment.allocations.count(), 0)


class BalanceTests(FinanceViewFixtureMixin, TestCase):
    def setUp(self):
        self.invoices = generate_invoices(
            self.agreement, through_date=date(2026, 10, 6), actor=self.finance_officer
        )

    def test_balance_is_billed_less_paid(self):
        self.assertEqual(outstanding_balance(self.agreement), Decimal("1000.00"))
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.assertEqual(outstanding_balance(self.agreement), Decimal("750.00"))

    def test_balance_by_student_matches_balance_by_agreement(self):
        self.assertEqual(
            outstanding_balance(self.student), outstanding_balance(self.agreement)
        )

    def test_cancelling_an_invoice_removes_it_from_the_balance(self):
        self.invoices[0].is_cancelled = True
        self.invoices[0].save(update_fields=["is_cancelled"])
        self.assertEqual(outstanding_balance(self.agreement), Decimal("750.00"))

    def test_cancelling_a_payment_restores_the_balance_and_keeps_the_record(self):
        """Reversal preserves history: the allocation row survives."""
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.assertEqual(outstanding_balance(self.agreement), Decimal("750.00"))

        cancel_payment(payment, reason="Bank reversal", actor=self.finance_officer)

        self.assertEqual(outstanding_balance(self.agreement), Decimal("1000.00"))
        self.assertEqual(payment.allocations.count(), 1)
        self.assertEqual(Payment.objects.count(), 1)

    def test_cancelling_a_payment_requires_a_reason(self):
        payment = self.make_payment()
        with self.assertRaises(ValidationError):
            cancel_payment(payment, reason="   ", actor=self.finance_officer)
        payment.refresh_from_db()
        self.assertIsNone(payment.cancelled_at)

    def test_a_cancelled_payment_cannot_be_allocated(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        cancel_payment(payment, reason="Bounced", actor=self.finance_officer)
        with self.assertRaises(ValidationError):
            allocate_payment(
                payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
            )

    def test_a_freed_invoice_can_be_paid_again_after_a_reversal(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        cancel_payment(payment, reason="Bounced", actor=self.finance_officer)

        replacement = self.make_payment(
            amount=Decimal("250.00"), receipt_number="RCP-REPLACEMENT"
        )
        allocate_payment(
            replacement, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.assertEqual(outstanding_balance(self.agreement), Decimal("750.00"))


class DepositLedgerTests(FinanceViewFixtureMixin, TestCase):
    def setUp(self):
        self.deposit = self.make_deposit(amount_required=Decimal("500.00"))

    def receive(self, amount="500.00"):
        return record_deposit_receipt(
            self.deposit,
            amount=Decimal(amount),
            received_on=date(2026, 9, 1),
            actor=self.finance_officer,
        )

    def test_deduction_requires_a_reason_at_the_service_boundary(self):
        self.receive()
        with self.assertRaises(ValidationError):
            deduct_from_deposit(
                self.deposit,
                reason="   ",
                amount=Decimal("50.00"),
                actor=self.finance_officer,
            )
        self.assertEqual(self.deposit.deductions.count(), 0)

    def test_deductions_reduce_the_amount_held(self):
        self.receive()
        deduct_from_deposit(
            self.deposit, reason="Cleaning", amount=Decimal("80.00"), actor=self.finance_officer
        )
        self.assertEqual(deposit_held(self.deposit), Decimal("420.00"))

    def test_deducting_more_than_is_held_is_refused(self):
        self.receive()
        deduct_from_deposit(
            self.deposit, reason="Damage", amount=Decimal("450.00"), actor=self.finance_officer
        )
        with self.assertRaises(ValidationError):
            deduct_from_deposit(
                self.deposit,
                reason="More damage",
                amount=Decimal("100.00"),
                actor=self.finance_officer,
            )
        self.assertEqual(self.deposit.deductions.count(), 1)

    def test_deducting_before_receipt_is_refused(self):
        with self.assertRaises(ValidationError):
            deduct_from_deposit(
                self.deposit,
                reason="Damage",
                amount=Decimal("10.00"),
                actor=self.finance_officer,
            )

    def test_refund_is_limited_to_what_remains_after_deductions(self):
        self.receive()
        deduct_from_deposit(
            self.deposit, reason="Damage", amount=Decimal("120.00"), actor=self.finance_officer
        )
        with self.assertRaises(ValidationError):
            refund_deposit(
                self.deposit,
                amount=Decimal("500.00"),
                refunded_on=date(2027, 6, 20),
                actor=self.finance_officer,
            )

        refund_deposit(
            self.deposit,
            amount=Decimal("380.00"),
            refunded_on=date(2027, 6, 20),
            actor=self.finance_officer,
        )
        self.deposit.refresh_from_db()
        self.assertEqual(self.deposit.amount_refunded, Decimal("380.00"))
        self.assertEqual(deposit_held(self.deposit), ZERO)

    def test_refund_keeps_the_deduction_history(self):
        self.receive()
        deduct_from_deposit(
            self.deposit, reason="Damage", amount=Decimal("120.00"), actor=self.finance_officer
        )
        refund_deposit(
            self.deposit,
            amount=Decimal("380.00"),
            refunded_on=date(2027, 6, 20),
            actor=self.finance_officer,
        )
        self.assertEqual(self.deposit.deductions.count(), 1)
        self.assertEqual(deposit_deducted(self.deposit), Decimal("120.00"))

    def test_a_refunded_deposit_is_closed_to_further_changes(self):
        self.receive()
        refund_deposit(
            self.deposit,
            amount=Decimal("500.00"),
            refunded_on=date(2027, 6, 20),
            actor=self.finance_officer,
        )
        with self.assertRaises(ValidationError):
            deduct_from_deposit(
                self.deposit,
                reason="Late damage",
                amount=Decimal("10.00"),
                actor=self.finance_officer,
            )
        with self.assertRaises(ValidationError):
            refund_deposit(
                self.deposit,
                amount=Decimal("1.00"),
                refunded_on=date(2027, 6, 21),
                actor=self.finance_officer,
            )

    def test_a_deposit_cannot_be_received_twice(self):
        self.receive()
        with self.assertRaises(ValidationError):
            self.receive()

    def test_deduction_cannot_cite_another_students_invoice(self):
        self.receive()
        _, _, rival_agreement = self.make_rival_agreement()
        foreign = generate_invoices(
            rival_agreement, through_date=date(2030, 9, 20), actor=self.finance_officer
        )[0]
        with self.assertRaises(ValidationError):
            deduct_from_deposit(
                self.deposit,
                reason="Arrears",
                amount=Decimal("50.00"),
                actor=self.finance_officer,
                invoice=foreign,
            )

    def test_a_refund_smaller_than_the_held_amount_is_refused(self):
        """Raised in review: a short refund would strand the remainder.

        There is one amount_refunded field, so accepting 100 of 500 would close
        the deposit with 400 unreturnable.
        """
        self.receive()
        with self.assertRaises(ValidationError):
            refund_deposit(
                self.deposit,
                amount=Decimal("100.00"),
                refunded_on=date(2027, 6, 20),
                actor=self.finance_officer,
            )
        self.deposit.refresh_from_db()
        self.assertIsNone(self.deposit.amount_refunded)
        self.assertEqual(deposit_held(self.deposit), Decimal("500.00"))

    def test_a_zero_refund_is_refused_while_funds_are_held(self):
        self.receive()
        with self.assertRaises(ValidationError):
            refund_deposit(
                self.deposit,
                amount=ZERO,
                refunded_on=date(2027, 6, 20),
                actor=self.finance_officer,
            )
        self.deposit.refresh_from_db()
        self.assertIsNone(self.deposit.amount_refunded)

    def test_a_fully_deducted_deposit_closes_with_a_zero_refund(self):
        self.receive()
        deduct_from_deposit(
            self.deposit,
            reason="Damage",
            amount=Decimal("500.00"),
            actor=self.finance_officer,
        )
        refund_deposit(
            self.deposit,
            amount=ZERO,
            refunded_on=date(2027, 6, 20),
            actor=self.finance_officer,
        )
        self.deposit.refresh_from_db()
        self.assertEqual(self.deposit.amount_refunded, ZERO)

    def test_withholding_part_of_a_deposit_is_recorded_as_a_deduction(self):
        """The supported route to returning only part of a deposit."""
        self.receive()
        deduct_from_deposit(
            self.deposit,
            reason="Unpaid rent",
            amount=Decimal("100.00"),
            actor=self.finance_officer,
        )
        refund_deposit(
            self.deposit,
            amount=Decimal("400.00"),
            refunded_on=date(2027, 6, 20),
            actor=self.finance_officer,
        )
        self.deposit.refresh_from_db()
        self.assertEqual(self.deposit.amount_refunded, Decimal("400.00"))
        self.assertEqual(deposit_deducted(self.deposit), Decimal("100.00"))
        self.assertEqual(deposit_held(self.deposit), ZERO)


class CancelledInvoiceReleasesFundsTests(FinanceViewFixtureMixin, TestCase):
    """Raised in review: cancelling an allocated invoice must not trap money."""

    def setUp(self):
        self.invoices = generate_invoices(
            self.agreement, through_date=date(2026, 10, 6), actor=self.finance_officer
        )

    def test_cancelling_an_invoice_frees_the_payment_it_absorbed(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.assertEqual(payment_unapplied(payment), ZERO)

        self.invoices[0].is_cancelled = True
        self.invoices[0].save(update_fields=["is_cancelled"])

        self.assertEqual(payment_unapplied(payment), Decimal("250.00"))

    def test_the_freed_amount_can_be_allocated_to_another_invoice(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.invoices[0].is_cancelled = True
        self.invoices[0].save(update_fields=["is_cancelled"])

        allocate_payment(
            payment, {self.invoices[1]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.assertEqual(invoice_outstanding(self.invoices[1]), ZERO)
        self.assertEqual(payment_unapplied(payment), ZERO)

    def test_the_allocation_form_uses_freed_funds_after_invoice_cancellation(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.invoices[0].is_cancelled = True
        self.invoices[0].save(update_fields=["is_cancelled"])

        form = PaymentAllocationForm(
            {"invoice": self.invoices[1].pk, "amount": "250.00"},
            payment=payment,
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_the_original_allocation_is_kept_for_the_audit_trail(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.invoices[0].is_cancelled = True
        self.invoices[0].save(update_fields=["is_cancelled"])

        self.assertEqual(payment.allocations.count(), 1)
        self.assertEqual(
            payment.allocations.get().invoice_id, self.invoices[0].pk
        )

    def test_balance_and_unapplied_funds_stay_consistent(self):
        payment = self.make_payment(amount=Decimal("250.00"))
        allocate_payment(
            payment, {self.invoices[0]: Decimal("250.00")}, actor=self.finance_officer
        )
        self.invoices[0].is_cancelled = True
        self.invoices[0].save(update_fields=["is_cancelled"])

        # Three of four periods are still owed, and the money is free again.
        self.assertEqual(outstanding_balance(self.agreement), Decimal("750.00"))
        self.assertEqual(payment_unapplied(payment), Decimal("250.00"))


class GenerationLockingTests(FinanceViewFixtureMixin, TestCase):
    """Raised in review: the first run had no invoice rows to lock."""

    def test_the_agreement_row_is_locked_before_periods_are_read(self):
        with CaptureQueriesContext(connection) as queries:
            generate_invoices(
                self.agreement,
                through_date=date(2026, 9, 22),
                actor=self.finance_officer,
            )
        locking = [
            q["sql"]
            for q in queries
            if "FOR UPDATE" in q["sql"] and "agreements_agreement" in q["sql"]
        ]
        self.assertTrue(
            locking, "generate_invoices must lock the agreement row first"
        )
