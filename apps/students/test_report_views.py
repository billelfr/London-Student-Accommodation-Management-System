from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role

from .models import ApplicationStatus
from .services import register_student
from .test_reports import make_application, make_booking
from apps.bookings.models import BookingStatus

User = get_user_model()

REPORT_URL = "students:application_report"
STATUS_URL = "students:my_application_status"
STAFF_ROLE_NAMES = ("accommodation_officer", "residence_manager", "manager")


def make_staff(role_name):
    role, _ = Role.objects.get_or_create(name=role_name)
    return User.objects.create_user(
        email=f"{role_name}@example.com", password="StrongPass123!", role=role
    )


def make_registered_student(name):
    return register_student(
        email=f"{name}@example.com",
        password="StrongPass123!",
        first_name=name.title(),
        last_name="Student",
    )


class ReportAccessTests(TestCase):
    def test_anonymous_user_is_sent_to_login(self):
        for name in (REPORT_URL, STATUS_URL):
            with self.subTest(view=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("login", response.url)

    def test_student_cannot_open_the_staff_report(self):
        student = make_registered_student("alice")
        self.client.force_login(student.user)
        self.assertEqual(self.client.get(reverse(REPORT_URL)).status_code, 403)

    def test_every_staff_role_can_open_the_report(self):
        for role_name in STAFF_ROLE_NAMES:
            with self.subTest(role=role_name):
                self.client.force_login(make_staff(role_name))
                self.assertEqual(self.client.get(reverse(REPORT_URL)).status_code, 200)

    def test_staff_cannot_open_the_student_status_page(self):
        for role_name in STAFF_ROLE_NAMES:
            with self.subTest(role=role_name):
                self.client.force_login(make_staff(role_name))
                self.assertEqual(self.client.get(reverse(STATUS_URL)).status_code, 403)


class StaffReportViewTests(TestCase):
    def setUp(self):
        P = ApplicationStatus
        self.draft = make_application(P.DRAFT)
        self.submitted = make_application(P.SUBMITTED)
        self.accepted = make_application(P.ACCEPTED)
        self.rejected = make_application(P.REJECTED)
        make_booking(self.accepted, BookingStatus.CONFIRMED)
        self.client.force_login(make_staff("accommodation_officer"))

    def test_page_shows_the_known_numbers(self):
        response = self.client.get(reverse(REPORT_URL))
        report = response.context["report"]
        self.assertEqual(report["total"], 4)
        self.assertEqual(report["conversion"]["complete"], 3)
        self.assertEqual(report["conversion"]["converted"], 1)
        self.assertEqual(report["conversion"]["rate"], 33.3)
        self.assertContains(response, "33.3%")

    def test_status_rows_cover_every_status_and_add_up(self):
        response = self.client.get(reverse(REPORT_URL))
        rows = response.context["status_rows"]
        self.assertEqual(len(rows), len(ApplicationStatus.choices))
        self.assertEqual(sum(row["count"] for row in rows), 4)

    def test_status_filter_narrows_the_report(self):
        response = self.client.get(reverse(REPORT_URL), {"status": "accepted"})
        self.assertEqual(response.context["report"]["total"], 1)
        self.assertEqual(response.context["selected_status"], "accepted")

    def test_invalid_filter_values_do_not_break_the_page(self):
        response = self.client.get(
            reverse(REPORT_URL),
            {"status": "bogus", "academic_period": "abc", "residence": "-3", "type": "x"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report"]["total"], 4)

    def test_rate_shows_n_a_when_nothing_is_complete(self):
        response = self.client.get(reverse(REPORT_URL), {"status": "draft"})
        self.assertContains(response, "n/a")

    def test_empty_database_renders(self):
        from .models import Application

        Application.objects.all().delete()
        response = self.client.get(reverse(REPORT_URL))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report"]["total"], 0)


class StudentStatusViewTests(TestCase):
    def setUp(self):
        self.alice = make_registered_student("alice")
        self.bob = make_registered_student("bob")
        self.alice_apps = [
            make_application(ApplicationStatus.DRAFT, student=self.alice),
            make_application(ApplicationStatus.REJECTED, student=self.alice),
        ]
        self.bob_app = make_application(ApplicationStatus.SUBMITTED, student=self.bob)

    def test_student_sees_only_their_own_applications(self):
        self.client.force_login(self.alice.user)
        response = self.client.get(reverse(STATUS_URL))
        shown = [item["application"].pk for item in response.context["summary"]]
        self.assertEqual(sorted(shown), sorted(app.pk for app in self.alice_apps))
        self.assertNotIn(self.bob_app.pk, shown)

    def test_page_shows_the_status_and_the_booking(self):
        application = self.alice_apps[1]
        application.decision_reason = "Incomplete documents"
        application.save()
        make_booking(application, BookingStatus.CANCELLED)
        self.client.force_login(self.alice.user)
        response = self.client.get(reverse(STATUS_URL))
        self.assertContains(response, "Rejected")
        self.assertContains(response, "Incomplete documents")
        self.assertContains(response, "Cancelled")

    def test_student_without_applications_sees_a_message(self):
        newcomer = make_registered_student("newcomer")
        self.client.force_login(newcomer.user)
        response = self.client.get(reverse(STATUS_URL))
        self.assertContains(response, "no applications")
