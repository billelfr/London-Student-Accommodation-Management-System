from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal
import io
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.bookings.models import Booking, BookingStatus
from apps.bookings.services import cancel, confirm, create_offer, decline, expire_offers
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    PeriodUnit,
    Rate,
    Residence,
    StatusHistory,
    UnitStatus,
    Unavailability,
)
from apps.operations.models import AuditLog
from apps.students.models import AcademicPeriod, ApplicationStatus
from apps.students.services import create_application, register_student

from .models import (
    Agreement,
    AgreementStatus,
    BillingUnit,
    Inspection,
    InspectionKind,
    ItemCondition,
)
from .services import (
    accept_agreement,
    cancel_agreement,
    create_agreement,
    record_inspection,
    send_agreement,
)


User = get_user_model()


class LifecycleFixtureMixin:
    @classmethod
    def setUpTestData(cls):
        cls.student = register_student(
            email="lifecycle_student@example.com",
            password="StrongPass123!",
            first_name="Lea",
            last_name="Nguyen",
        )
        cls.other_student = register_student(
            email="lifecycle_other@example.com",
            password="StrongPass123!",
            first_name="Mo",
            last_name="Khan",
        )
        cls.staff_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        cls.staff = User.objects.create_user(
            email="lifecycle_staff@example.com",
            password="StrongPass123!",
            role=cls.staff_role,
        )
        cls.residence = Residence.objects.create(
            code="LIFE1",
            name="Lifecycle House",
            address="1 Test Road",
            borough="Camden",
            postcode="NW1 1AA",
        )
        building = Building.objects.create(residence=cls.residence, name="Block A")
        floor = Floor.objects.create(building=building, floor_number=1)
        cls.room_type = AccommodationType.objects.create(name="Lifecycle studio", capacity=2)
        cls.room = Accommodation.objects.create(
            code="LIFE1-A-101",
            floor=floor,
            type=cls.room_type,
            room_number="101",
            capacity=2,
            reference_weekly_rate=Decimal("225.00"),
        )
        cls.rate = Rate.objects.create(
            residence=cls.residence,
            type=cls.room_type,
            unit=PeriodUnit.WEEK,
            amount=Decimal("220.00"),
            deposit_amount=Decimal("500.00"),
            valid_from=date(2026, 1, 1),
            valid_to=date(2027, 12, 31),
            bills_included=True,
            included_bills="Water, heating",
        )
        cls.application = create_application(
            cls.student,
            arrival_date=date(2027, 1, 10),
            end_date=date(2027, 6, 30),
        )
        cls.application.status = ApplicationStatus.ACCEPTED
        cls.application.save(update_fields=["status"])

    def make_confirmed_booking(self):
        return Booking.objects.create(
            student=self.student,
            accommodation=self.room,
            application=self.application,
            start_date=date(2027, 1, 10),
            end_date=date(2027, 6, 30),
            status=BookingStatus.CONFIRMED,
            confirmed_at=timezone.now(),
        )


class BookingLifecycleTests(LifecycleFixtureMixin, TestCase):
    def test_expiry_management_command_runs_and_reports_updated_offers(self):
        offer = create_offer(self.application, self.room, actor=self.staff)
        offer.offer_expires_at = timezone.now() - timedelta(seconds=1)
        offer.save(update_fields=["offer_expires_at"])
        output = io.StringIO()

        call_command("expire_booking_offers", stdout=output)

        offer.refresh_from_db()
        self.assertEqual(offer.status, BookingStatus.EXPIRED)
        self.assertIn("Expired 1 booking offer", output.getvalue())
        audit = AuditLog.objects.get(
            action="booking_offer_expired",
            entity="bookings.booking",
            entity_id=offer.pk,
        )
        self.assertIsNone(audit.user)
        self.assertEqual(audit.details["actor"], "system")
        self.assertIsNotNone(audit.created_at)

    @patch("apps.bookings.services.log_action", side_effect=RuntimeError("audit failed"))
    def test_offer_creation_rolls_back_if_audit_write_fails(self, _log_action):
        with self.assertRaisesRegex(RuntimeError, "audit failed"):
            create_offer(self.application, self.room, actor=self.staff)
        self.assertFalse(Booking.objects.filter(application=self.application).exists())

    def test_expiry_is_persisted_and_releases_dates_for_a_new_offer(self):
        old_offer = create_offer(
            self.application,
            self.room,
            start_date=date(2027, 1, 10),
            end_date=date(2027, 6, 30),
            actor=self.staff,
        )
        now = timezone.now()
        old_offer.offer_expires_at = now - timedelta(seconds=1)
        old_offer.save(update_fields=["offer_expires_at"])

        self.assertEqual(expire_offers(now=now), 1)
        old_offer.refresh_from_db()
        self.assertEqual(old_offer.status, BookingStatus.EXPIRED)
        self.assertIsNotNone(old_offer.closed_at)

        new_offer = create_offer(
            self.application,
            self.room,
            start_date=date(2027, 1, 10),
            end_date=date(2027, 6, 30),
            actor=self.staff,
        )
        self.assertEqual(new_offer.status, BookingStatus.OFFERED)

    def test_offer_transitions_reject_invalid_states(self):
        offer = create_offer(self.application, self.room, actor=self.staff)
        declined = decline(offer, actor=self.student.user)
        self.assertEqual(declined.status, BookingStatus.DECLINED)
        with self.assertRaises(ValidationError):
            confirm(declined, actor=self.student.user)
        with self.assertRaises(ValidationError):
            cancel(declined, actor=self.staff)

        second_application = create_application(
            self.other_student,
            arrival_date=date(2027, 7, 1),
            end_date=date(2027, 8, 1),
        )
        second_application.status = ApplicationStatus.ACCEPTED
        second_application.save(update_fields=["status"])
        other_offer = create_offer(
            second_application,
            self.room,
            start_date=date(2027, 7, 1),
            end_date=date(2027, 8, 1),
            actor=self.staff,
        )
        confirmed = confirm(other_offer, actor=self.other_student.user)
        self.assertEqual(confirmed.status, BookingStatus.CONFIRMED)
        cancelled = cancel(confirmed, actor=self.staff)
        self.assertEqual(cancelled.status, BookingStatus.CANCELLED)

    def test_room_availability_rejects_unavailable_room(self):
        self.room.status = UnitStatus.MAINTENANCE
        self.room.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            create_offer(self.application, self.room, actor=self.staff)

    def test_offer_rejects_date_ranges_blocked_by_unavailability(self):
        Unavailability.objects.create(
            accommodation=self.room,
            start_date=date(2027, 2, 1),
            end_date=date(2027, 2, 14),
            reason="Planned repairs",
        )
        with self.assertRaises(ValidationError):
            create_offer(
                self.application,
                self.room,
                start_date=date(2027, 2, 10),
                end_date=date(2027, 2, 20),
                actor=self.staff,
            )

    def test_confirmation_rechecks_availability_after_offer(self):
        offer = create_offer(self.application, self.room, actor=self.staff)
        Unavailability.objects.create(
            accommodation=self.room,
            start_date=date(2027, 2, 1),
            end_date=date(2027, 2, 14),
            reason="Emergency repair",
        )
        with self.assertRaises(ValidationError):
            confirm(offer, actor=self.student.user)
        offer.refresh_from_db()
        self.assertEqual(offer.status, BookingStatus.OFFERED)


class AgreementLifecycleTests(LifecycleFixtureMixin, TestCase):
    def setUp(self):
        self.booking = self.make_confirmed_booking()

    def test_agreement_snapshots_rate_occupants_and_retains_versions(self):
        first = create_agreement(
            self.booking,
            actor=self.staff,
            occupants=[self.other_student],
        )
        self.assertEqual(first.version, 1)
        self.assertEqual(first.rent_amount, Decimal("220.00"))
        self.assertEqual(first.billing_unit, BillingUnit.WEEK)
        self.assertEqual(first.deposit_amount, Decimal("500.00"))
        self.assertEqual(first.included_services, "Water, heating")
        self.assertSetEqual(
            set(first.occupants.values_list("student_id", flat=True)),
            {self.student.pk, self.other_student.pk},
        )
        audit = AuditLog.objects.get(
            action="agreement_created",
            entity="agreements.agreement",
            entity_id=first.pk,
        )
        self.assertEqual(audit.user, self.staff)
        self.assertIsNotNone(audit.created_at)

        self.rate.amount = Decimal("260.00")
        self.rate.save(update_fields=["amount"])
        with self.assertRaises(ValidationError):
            create_agreement(self.booking, actor=self.staff)
        cancel_agreement(first, actor=self.staff)
        second = create_agreement(self.booking, actor=self.staff)
        self.assertEqual(second.version, 2)
        self.assertEqual(second.rent_amount, Decimal("260.00"))
        first.refresh_from_db()
        self.assertEqual(first.rent_amount, Decimal("220.00"))
        self.assertEqual(first.status, AgreementStatus.CANCELLED)

    def test_agreement_uses_shared_period_rate_selection_and_snapshots_discount(self):
        period = AcademicPeriod.objects.create(
            name="2027 spring",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 6, 30),
        )
        self.application.academic_period = period
        self.application.save(update_fields=["academic_period"])
        selected_rate = Rate.objects.create(
            residence=self.residence,
            type=self.room.type,
            academic_period=period,
            unit=PeriodUnit.WEEK,
            amount=Decimal("250.00"),
            discount_percent=Decimal("10.00"),
            valid_from=date(2027, 1, 1),
            valid_to=date(2027, 6, 30),
        )

        agreement = create_agreement(self.booking, actor=self.staff)
        self.assertEqual(agreement.rent_amount, Decimal("225.00"))
        self.assertEqual(agreement.billing_unit, selected_rate.unit)

    def test_properties_and_agreement_billing_units_are_explicitly_mapped(self):
        self.rate.unit = PeriodUnit.MONTH
        self.rate.save(update_fields=["unit"])
        agreement = create_agreement(self.booking, actor=self.staff)
        self.assertEqual(agreement.billing_unit, BillingUnit.MONTH)

    @patch("apps.agreements.services.log_action", side_effect=RuntimeError("audit failed"))
    def test_agreement_creation_rolls_back_if_audit_write_fails(self, _log_action):
        with self.assertRaisesRegex(RuntimeError, "audit failed"):
            create_agreement(self.booking, actor=self.staff)
        self.assertFalse(Agreement.objects.filter(booking=self.booking).exists())

    def test_agreement_requires_confirmed_booking_and_valid_rate(self):
        self.booking.status = BookingStatus.OFFERED
        self.booking.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            create_agreement(self.booking, actor=self.staff)

        self.booking.status = BookingStatus.CONFIRMED
        self.booking.start_date = date(2028, 1, 10)
        self.booking.end_date = date(2028, 6, 30)
        self.booking.save(update_fields=["status", "start_date", "end_date"])
        with self.assertRaises(ValidationError):
            create_agreement(self.booking, actor=self.staff)

    def test_occupant_count_cannot_exceed_accommodation_capacity(self):
        third_student = register_student(
            email="lifecycle_third@example.com",
            password="StrongPass123!",
            first_name="Nora",
            last_name="Ali",
        )
        with self.assertRaises(ValidationError):
            create_agreement(
                self.booking,
                actor=self.staff,
                occupants=[self.other_student, third_student],
            )
        self.assertFalse(Agreement.objects.filter(booking=self.booking).exists())

    def test_agreement_acceptance_is_limited_to_occupants(self):
        agreement = create_agreement(self.booking, actor=self.staff)
        send_agreement(agreement, actor=self.staff)
        with self.assertRaises(ValidationError):
            accept_agreement(agreement, actor=self.other_student.user)
        accepted = accept_agreement(agreement, actor=self.student.user)
        self.assertEqual(accepted.status, AgreementStatus.ACCEPTED)
        self.assertIsNotNone(accepted.accepted_at)

    def test_booking_agreement_views_are_scoped_to_staff_and_occupants(self):
        agreement = create_agreement(self.booking, actor=self.staff)
        list_url = reverse(
            "agreements:booking_agreements", args=[self.booking.pk]
        )
        detail_url = reverse("agreements:detail", args=[agreement.pk])

        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(list_url).status_code, 200)
        self.assertEqual(self.client.get(detail_url).status_code, 200)

        self.client.force_login(self.other_student.user)
        self.assertEqual(self.client.get(list_url).status_code, 403)
        self.assertEqual(self.client.get(detail_url).status_code, 403)

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(list_url).status_code, 200)

    def test_checkin_checkout_retain_inspections_and_close_lifecycle(self):
        agreement = create_agreement(self.booking, actor=self.staff)
        send_agreement(agreement, actor=self.staff)
        accept_agreement(agreement, actor=self.student.user)

        check_in = record_inspection(
            self.booking,
            kind=InspectionKind.CHECK_IN,
            actor=self.staff,
            keys_count=2,
            items=[
                {
                    "item_name": "Desk",
                    "item_condition": ItemCondition.GOOD,
                    "comment": "No damage",
                }
            ],
        )
        agreement.refresh_from_db()
        self.booking.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(agreement.status, AgreementStatus.ACTIVE)
        self.assertEqual(self.room.status, UnitStatus.OCCUPIED)
        self.assertEqual(check_in.items.count(), 1)
        self.assertTrue(StatusHistory.objects.filter(accommodation=self.room).exists())

        check_out = record_inspection(
            self.booking,
            kind=InspectionKind.CHECK_OUT,
            actor=self.staff,
            items=[
                {
                    "item_name": "Desk",
                    "item_condition": ItemCondition.WORN,
                    "comment": "Wear recorded at check-out",
                }
            ],
        )
        agreement.refresh_from_db()
        self.booking.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(check_out.kind, InspectionKind.CHECK_OUT)
        self.assertEqual(agreement.status, AgreementStatus.COMPLETED)
        self.assertEqual(self.booking.status, BookingStatus.COMPLETED)
        self.assertEqual(self.room.status, UnitStatus.AVAILABLE)
        self.assertEqual(Inspection.objects.filter(booking=self.booking).count(), 2)

    def test_checkout_keeps_room_in_maintenance_when_unavailability_is_active(self):
        agreement = create_agreement(self.booking, actor=self.staff)
        send_agreement(agreement, actor=self.staff)
        accept_agreement(agreement, actor=self.student.user)
        record_inspection(
            self.booking,
            kind=InspectionKind.CHECK_IN,
            actor=self.staff,
            inspected_at=timezone.make_aware(datetime(2027, 1, 10, 12)),
        )
        Unavailability.objects.create(
            accommodation=self.room,
            start_date=date(2027, 6, 20),
            end_date=None,
            reason="Maintenance still in progress",
        )

        record_inspection(
            self.booking,
            kind=InspectionKind.CHECK_OUT,
            actor=self.staff,
            inspected_at=timezone.make_aware(datetime(2027, 6, 30, 12)),
        )

        self.room.refresh_from_db()
        self.assertEqual(self.room.status, UnitStatus.MAINTENANCE)

    def test_active_agreement_cannot_be_cancelled_or_booking_cancelled(self):
        agreement = create_agreement(self.booking, actor=self.staff)
        send_agreement(agreement, actor=self.staff)
        accept_agreement(agreement, actor=self.student.user)
        record_inspection(
            self.booking,
            kind=InspectionKind.CHECK_IN,
            actor=self.staff,
        )
        agreement.refresh_from_db()
        with self.assertRaises(ValidationError):
            cancel_agreement(agreement, actor=self.staff)
        with self.assertRaises(ValidationError):
            cancel(self.booking, actor=self.staff)

    def test_checkout_requires_checkin_and_inspection_kinds_are_unique(self):
        agreement = create_agreement(self.booking, actor=self.staff)
        send_agreement(agreement, actor=self.staff)
        accept_agreement(agreement, actor=self.student.user)
        with self.assertRaises(ValidationError):
            record_inspection(
                self.booking,
                kind=InspectionKind.CHECK_OUT,
                actor=self.staff,
            )
        record_inspection(
            self.booking,
            kind=InspectionKind.CHECK_IN,
            actor=self.staff,
        )
        with self.assertRaises(ValidationError):
            record_inspection(
                self.booking,
                kind=InspectionKind.CHECK_IN,
                actor=self.staff,
            )


class BookingConcurrencyTests(LifecycleFixtureMixin, TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.student = register_student(
            email="concurrent_one@example.com",
            password="StrongPass123!",
            first_name="One",
            last_name="Student",
        )
        self.other_student = register_student(
            email="concurrent_two@example.com",
            password="StrongPass123!",
            first_name="Two",
            last_name="Student",
        )
        residence = Residence.objects.create(
            code="CONC1",
            name="Concurrent House",
            address="1 Parallel Road",
            borough="Camden",
            postcode="NW1 1AA",
        )
        building = Building.objects.create(residence=residence, name="Block A")
        floor = Floor.objects.create(building=building, floor_number=1)
        room_type = AccommodationType.objects.create(name="Concurrent room", capacity=1)
        self.room = Accommodation.objects.create(
            code="CONC1-A-101",
            floor=floor,
            type=room_type,
            room_number="101",
            capacity=1,
        )
        self.application = create_application(
            self.student,
            arrival_date=date(2027, 1, 10),
            end_date=date(2027, 6, 30),
        )
        self.application.status = ApplicationStatus.ACCEPTED
        self.application.save(update_fields=["status"])
        self.other_application = create_application(
            self.other_student,
            arrival_date=date(2027, 1, 10),
            end_date=date(2027, 6, 30),
        )
        self.other_application.status = ApplicationStatus.ACCEPTED
        self.other_application.save(update_fields=["status"])

    def test_concurrent_offer_requests_return_one_offer_and_one_conflict(self):
        if connection.vendor != "postgresql":
            self.skipTest("The booking overlap constraint requires PostgreSQL.")

        barrier = Barrier(2)

        def attempt_offer(application_id):
            close_old_connections()
            try:
                application = type(self.application).objects.get(pk=application_id)
                barrier.wait(timeout=10)
                try:
                    create_offer(application, self.room, actor=None)
                    return "created"
                except ValidationError:
                    return "overlap"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(
                    attempt_offer,
                    (self.application.pk, self.other_application.pk),
                )
            )
        self.assertCountEqual(results, ["created", "overlap"])
        self.assertEqual(
            Booking.objects.filter(
                accommodation=self.room,
                status=BookingStatus.OFFERED,
            ).count(),
            1,
        )
