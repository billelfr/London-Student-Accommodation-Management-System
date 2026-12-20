from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Role
from apps.bookings.models import Booking, BookingStatus
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    Residence,
)

from .models import AcademicPeriod, ApplicationStatus
from .services import (
    add_application_choice,
    create_application,
    create_guarantor,
    decide_application,
    register_student,
    submit_application,
    withdraw_application,
)
from .test_support import make_acceptable, make_submittable, take_under_review

User = get_user_model()


class DecideApplicationReasonTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="reason@example.com",
            password="StrongPass123!",
            first_name="Rita",
            last_name="Moore",
        )
        role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="reasonofficer@example.com", password="StrongPass123!", role=role
        )
        period = AcademicPeriod.objects.create(
            name="2026/27", start_date=date(2026, 9, 1), end_date=date(2027, 6, 30)
        )
        room_type = AccommodationType.objects.create(name="Studio", capacity=1)
        residence = Residence.objects.create(
            code="REASON-RES",
            name="Reason Hall",
            address="1 Reason Street",
            borough="Camden",
            postcode="NW1 1AA",
        )
        building = Building.objects.create(residence=residence, name="Block A")
        floor = Floor.objects.create(building=building, floor_number=1)
        self.accommodation = Accommodation.objects.create(
            code="REASON-A-101",
            floor=floor,
            type=room_type,
            room_number="101",
            capacity=1,
        )
        self.application = create_application(
            self.student,
            academic_period=period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        add_application_choice(self.application, choice_rank=1, type=room_type)
        guarantor = create_guarantor(self.student, full_name="Paul Moore")
        make_submittable(self.application, guarantor=guarantor)
        submit_application(self.application)
        # These tests are about the decision itself, so the file is already
        # complete and already under review when each one starts.
        make_acceptable(self.application, officer=self.officer)
        take_under_review(self.application, officer=self.officer)

    def test_rejection_without_reason_is_refused(self):
        with self.assertRaises(ValidationError):
            decide_application(
                self.application,
                staff_user=self.officer,
                status=ApplicationStatus.REJECTED,
            )
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.UNDER_REVIEW)
        self.assertIsNone(self.application.decided_at)

    def test_rejection_with_only_spaces_is_refused(self):
        with self.assertRaises(ValidationError):
            decide_application(
                self.application,
                staff_user=self.officer,
                status=ApplicationStatus.REJECTED,
                decision_reason="   ",
            )
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.UNDER_REVIEW)

    def test_rejection_with_reason_is_recorded(self):
        decide_application(
            self.application,
            staff_user=self.officer,
            status=ApplicationStatus.REJECTED,
            decision_reason="  Incomplete documents  ",
        )
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.REJECTED)
        self.assertEqual(self.application.decision_reason, "Incomplete documents")
        self.assertEqual(self.application.decided_by, self.officer)
        self.assertIsNotNone(self.application.decided_at)

    def test_acceptance_does_not_need_a_reason(self):
        decide_application(
            self.application,
            staff_user=self.officer,
            status=ApplicationStatus.ACCEPTED,
        )
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.ACCEPTED)

    def test_accepted_application_can_be_withdrawn_without_a_confirmed_booking(self):
        decide_application(
            self.application,
            staff_user=self.officer,
            status=ApplicationStatus.ACCEPTED,
        )

        withdraw_application(self.application)

        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.WITHDRAWN)

    def test_accepted_application_cannot_be_withdrawn_with_a_confirmed_booking(self):
        decide_application(
            self.application,
            staff_user=self.officer,
            status=ApplicationStatus.ACCEPTED,
        )
        Booking.objects.create(
            application=self.application,
            student=self.student,
            accommodation=self.accommodation,
            start_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
            status=BookingStatus.CONFIRMED,
        )

        with self.assertRaises(ValidationError):
            withdraw_application(self.application)

        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.ACCEPTED)
