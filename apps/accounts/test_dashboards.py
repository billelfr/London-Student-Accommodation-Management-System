from decimal import Decimal
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.operations.models import Message

from .models import Role


User = get_user_model()


class DashboardTemplateTests(TestCase):
    def setUp(self):
        self.student_role = Role.objects.create(name="student")
        self.manager_role = Role.objects.create(name="manager")
        self.officer_role = Role.objects.create(name="accommodation_officer")
        self.finance_role = Role.objects.create(name="finance")
        self.maintenance_role = Role.objects.create(name="maintenance")

        self.student = User.objects.create_user(
            email="dash-student@example.com",
            first_name="Sam",
            password="StrongPass123!",
            role=self.student_role,
        )
        self.manager = User.objects.create_user(
            email="dash-manager@example.com",
            password="StrongPass123!",
            role=self.manager_role,
        )
        self.officer = User.objects.create_user(
            email="dash-officer@example.com",
            password="StrongPass123!",
            role=self.officer_role,
        )
        self.finance = User.objects.create_user(
            email="dash-finance@example.com",
            password="StrongPass123!",
            role=self.finance_role,
        )
        self.maintenance = User.objects.create_user(
            email="dash-maint@example.com",
            password="StrongPass123!",
            role=self.maintenance_role,
        )

    def test_student_dashboard_renders_student_shell_and_sections(self):
        Message.objects.create(
            sender=self.manager,
            recipient=self.student,
            subject="Welcome note",
            body="Hello Sam",
        )
        self.client.force_login(self.student)
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/home_student.html")
        self.assertContains(response, "Welcome back, Sam")
        self.assertContains(response, "My Accommodation Summary")
        self.assertContains(response, "Quick Access (Favourites)")
        self.assertContains(response, "Recent Messages")
        self.assertContains(response, "1 unread")
        # Student must not see staff-only panels
        self.assertNotContains(response, "Operations Overview")

    def test_manager_dashboard_renders_all_kpi_panels(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/home_staff.html")
        self.assertContains(response, "Operations Overview")
        self.assertContains(response, "Occupancy Rate")
        self.assertContains(response, "Applications &amp; Bookings")
        self.assertContains(response, "Finance Overview")

    def test_officer_only_sees_admissions_panel(self):
        self.client.force_login(self.officer)
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Applications &amp; Bookings")
        self.assertNotContains(response, "Finance Overview")
        self.assertNotContains(response, "Occupancy Rate")

    def test_finance_only_sees_finance_panel(self):
        self.client.force_login(self.finance)
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Finance Overview")
        self.assertNotContains(response, "Applications &amp; Bookings")

    def test_unread_messages_context_processor_works_globally(self):
        Message.objects.create(
            sender=self.manager,
            recipient=self.student,
            subject="Badge check",
            body="Unread message",
        )
        self.client.force_login(self.student)
        response = self.client.get(reverse("students:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["unread_messages_count"], 1)
