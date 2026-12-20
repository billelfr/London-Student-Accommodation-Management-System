import itertools
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.bookings.models import Booking, BookingStatus
from apps.properties.models import (
    Accommodation,
    AccommodationType,
    Building,
    Floor,
    Residence,
)

from .models import (
    AcademicPeriod,
    Application,
    ApplicationChoice,
    ApplicationStatus,
    Student,
)
from .reports import (
    application_report,
    conversion,
    filter_applications,
    student_status_summary,
)

_counter = itertools.count(1)


def make_student():
    User = get_user_model()
    n = next(_counter)
    user = User.objects.create_user(
        **{User.USERNAME_FIELD: f"report{n}@example.com"}, password="pass12345"
    )
    return Student.objects.create(user=user)


def make_application(status, student=None, period=None):
    return Application.objects.create(
        student=student or make_student(),
        academic_period=period,
        arrival_date=date(2027, 1, 10),
        end_date=date(2027, 6, 30),
        status=status,
    )


def make_accommodation():
    n = next(_counter)
    residence = Residence.objects.create(
        code=f"R{n}", name=f"Residence {n}", address="1 High St",
        borough="Camden", postcode="NW1 0AA",
    )
    building = Building.objects.create(residence=residence, name="A")
    floor = Floor.objects.create(building=building, floor_number=1)
    room_type = AccommodationType.objects.create(name=f"Type {n}", capacity=1)
    return Accommodation.objects.create(
        code=f"ACC{n}", floor=floor, type=room_type, room_number="1", capacity=1
    )


def make_booking(application, status):
    return Booking.objects.create(
        application=application,
        student=application.student,
        accommodation=make_accommodation(),
        start_date=date(2027, 1, 10),
        end_date=date(2027, 6, 30),
        status=status,
    )


class ApplicationReportTests(TestCase):
    """Nine applications with a known spread, so the numbers can be checked by hand.

    draft 1, submitted 2, under review 1, accepted 3, rejected 1, withdrawn 1.
    Complete (submitted, under review, accepted, rejected, wait-listed): 7.
    Converted (confirmed or completed booking): the two accepted ones = 2.
    """

    def setUp(self):
        self.period = AcademicPeriod.objects.create(
            name="2026/27", start_date=date(2026, 9, 1), end_date=date(2027, 6, 30)
        )
        P = ApplicationStatus
        self.draft = make_application(P.DRAFT)
        self.submitted_a = make_application(P.SUBMITTED)
        self.submitted_b = make_application(P.SUBMITTED)
        self.under_review = make_application(P.UNDER_REVIEW)
        self.accepted_confirmed = make_application(P.ACCEPTED, period=self.period)
        self.accepted_completed = make_application(P.ACCEPTED, period=self.period)
        self.accepted_cancelled = make_application(P.ACCEPTED)
        self.rejected = make_application(P.REJECTED)
        self.withdrawn = make_application(P.WITHDRAWN)

        make_booking(self.accepted_confirmed, BookingStatus.CONFIRMED)
        make_booking(self.accepted_completed, BookingStatus.COMPLETED)
        make_booking(self.accepted_cancelled, BookingStatus.CANCELLED)
        make_booking(self.submitted_b, BookingStatus.OFFERED)

    def test_counts_per_status_add_up_to_the_total(self):
        report = application_report()
        counts = {status: n for status, _, n in report["by_status"]}
        self.assertEqual(report["total"], 9)
        self.assertEqual(counts["draft"], 1)
        self.assertEqual(counts["submitted"], 2)
        self.assertEqual(counts["under_review"], 1)
        self.assertEqual(counts["accepted"], 3)
        self.assertEqual(counts["rejected"], 1)
        self.assertEqual(counts["withdrawn"], 1)
        self.assertEqual(counts["incomplete"], 0)
        self.assertEqual(counts["wait_listed"], 0)
        self.assertEqual(sum(counts.values()), report["total"])

    def test_every_status_is_listed_even_with_zero(self):
        statuses = [status for status, _, _ in application_report()["by_status"]]
        self.assertEqual(statuses, [value for value, _ in ApplicationStatus.choices])

    def test_conversion_counts_only_kept_bookings(self):
        result = application_report()["conversion"]
        self.assertEqual(result["complete"], 7)
        self.assertEqual(result["converted"], 2)
        self.assertEqual(result["rate"], 28.6)

    def test_offered_and_cancelled_bookings_do_not_count(self):
        applications = Application.objects.filter(
            pk__in=[self.submitted_b.pk, self.accepted_cancelled.pk]
        )
        result = conversion(applications)
        self.assertEqual(result["complete"], 2)
        self.assertEqual(result["converted"], 0)
        self.assertEqual(result["rate"], 0.0)

    def test_application_with_two_kept_bookings_counts_once(self):
        make_booking(self.accepted_confirmed, BookingStatus.COMPLETED)
        self.assertEqual(application_report()["conversion"]["converted"], 2)

    def test_rate_is_none_when_there_is_no_complete_application(self):
        report = application_report(status=ApplicationStatus.DRAFT)
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["conversion"]["complete"], 0)
        self.assertIsNone(report["conversion"]["rate"])

    def test_filter_by_period(self):
        report = application_report(academic_period=self.period)
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["conversion"]["rate"], 100.0)

    def test_filter_by_status(self):
        self.assertEqual(
            application_report(status=ApplicationStatus.ACCEPTED)["total"], 3
        )


class ChoiceBreakdownTests(TestCase):
    def setUp(self):
        self.studio = AccommodationType.objects.create(name="Studio", capacity=1)
        self.single = AccommodationType.objects.create(name="Single", capacity=1)
        self.camden = Residence.objects.create(
            code="CAM", name="Camden House", address="1 High St",
            borough="Camden", postcode="NW1 0AA",
        )
        self.one = make_application(ApplicationStatus.SUBMITTED)
        self.two = make_application(ApplicationStatus.SUBMITTED)
        self.three = make_application(ApplicationStatus.SUBMITTED)
        ApplicationChoice.objects.create(
            application=self.one, choice_rank=1, type=self.studio,
            residence=self.camden,
        )
        ApplicationChoice.objects.create(
            application=self.one, choice_rank=2, type=self.single, borough="Islington"
        )
        ApplicationChoice.objects.create(
            application=self.two, choice_rank=1, type=self.studio, borough="Islington"
        )
        ApplicationChoice.objects.create(
            application=self.three, choice_rank=1, type=self.single
        )

    def test_breakdown_uses_the_first_choice_only(self):
        report = application_report()
        self.assertEqual(dict(report["by_type"]), {"Studio": 2, "Single": 1})
        self.assertEqual(
            dict(report["by_borough"]),
            {"Camden": 1, "Islington": 1, "Not specified": 1},
        )
        self.assertEqual(
            dict(report["by_residence"]), {"Camden House": 1, "No preference": 2}
        )

    def test_filter_matches_any_choice_without_duplicating_applications(self):
        applications = filter_applications(borough="islington")
        self.assertEqual(
            sorted(applications.values_list("pk", flat=True)),
            sorted([self.one.pk, self.two.pk]),
        )

    def test_filter_by_residence_and_type(self):
        self.assertEqual(filter_applications(residence=self.camden).count(), 1)
        self.assertEqual(filter_applications(accommodation_type=self.single).count(), 2)


class StudentStatusSummaryTests(TestCase):
    def test_a_student_sees_only_their_own_applications(self):
        alice, bob = make_student(), make_student()
        alice_apps = [
            make_application(ApplicationStatus.DRAFT, student=alice),
            make_application(ApplicationStatus.ACCEPTED, student=alice),
        ]
        bob_app = make_application(ApplicationStatus.SUBMITTED, student=bob)

        seen = [row["application"].pk for row in student_status_summary(alice)]
        self.assertEqual(sorted(seen), sorted(app.pk for app in alice_apps))
        self.assertNotIn(bob_app.pk, seen)

    def test_summary_shows_status_label_reason_and_bookings(self):
        student = make_student()
        application = make_application(ApplicationStatus.REJECTED, student=student)
        application.decision_reason = "Incomplete documents"
        application.save()
        make_booking(application, BookingStatus.CANCELLED)

        row = student_status_summary(student)[0]
        self.assertEqual(row["status_label"], "Rejected")
        self.assertEqual(row["decision_reason"], "Incomplete documents")
        self.assertEqual(row["bookings"][0][1], "Cancelled")

    def test_student_without_applications_gets_an_empty_list(self):
        self.assertEqual(student_status_summary(make_student()), [])
