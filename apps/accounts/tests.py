from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.operations.models import AuditLog

from .models import Role


User = get_user_model()


class AccountAuthenticationTests(TestCase):
    def setUp(self):
        self.student_role = Role.objects.create(name="student")
        self.manager_role = Role.objects.create(name="manager")
        self.student = User.objects.create_user(
            email="student@example.com",
            password="StrongPass123!",
            role=self.student_role,
        )
        self.manager = User.objects.create_user(
            email="manager@example.com",
            password="StrongPass123!",
            role=self.manager_role,
        )

    def test_login_accepts_email_and_redirects_home(self):
        response = self.client.post(
            reverse("login"),
            {"email": "student@example.com", "password": "StrongPass123!"},
        )
        self.assertRedirects(response, reverse("home"))
        self.assertTrue(self.client.session["_auth_user_id"])

    def test_inactive_user_cannot_log_in(self):
        self.student.is_active = False
        self.student.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("login"),
            {"username": "student@example.com", "password": "StrongPass123!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct")

    def test_logout_clears_session(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_manager_can_list_accounts(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("accounts:account_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "student@example.com")

    def test_student_cannot_list_accounts(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("accounts:account_list"))
        self.assertEqual(response.status_code, 403)

    def test_user_admin_disables_deletion_to_preserve_history(self):
        user_admin = admin.site._registry[User]
        role_admin = admin.site._registry[Role]
        request = RequestFactory().get("/admin/accounts/user/")
        request.user = self.manager
        self.assertFalse(admin.site.has_permission(request))
        self.assertFalse(user_admin.has_module_permission(request))
        # RoleAdmin's manager hook is defense in depth; AdminSite denies this
        # default manager first because account forms do not grant is_staff.
        self.assertTrue(role_admin.has_module_permission(request))
        self.assertFalse(user_admin.has_delete_permission(request))

    def test_account_route_redirects_anonymous_to_login(self):
        response = self.client.get(reverse("accounts:account_list"))
        self.assertRedirects(
            response,
            f'{reverse("login")}?next={reverse("accounts:account_list")}',
        )

    def test_manager_can_create_and_deactivate_account(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("accounts:account_create"),
            {
                "email": "officer@example.com",
                "first_name": "Alex",
                "last_name": "Officer",
                "phone": "",
                "role": self.student_role.pk,
                "is_active": "on",
                "password1": "AnotherPass123!",
                "password2": "AnotherPass123!",
            },
        )
        account = User.objects.get(email="officer@example.com")
        self.assertRedirects(
            response,
            reverse("accounts:account_detail", kwargs={"pk": account.pk}),
        )
        created = AuditLog.objects.get(action="account_created", entity_id=account.pk)
        self.assertEqual(created.user, self.manager)
        self.assertEqual(created.entity, "accounts.user")
        self.assertIsNotNone(created.created_at)

        response = self.client.post(
            reverse("accounts:account_toggle_active", kwargs={"pk": account.pk})
        )
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        deactivated = AuditLog.objects.get(
            action="account_deactivated", entity_id=account.pk
        )
        self.assertEqual(deactivated.user, self.manager)
        self.assertIsNotNone(deactivated.created_at)
        self.assertRedirects(
            response,
            reverse("accounts:account_detail", kwargs={"pk": account.pk}),
        )

    @patch("apps.accounts.views.log_action", side_effect=RuntimeError("audit unavailable"))
    def test_account_creation_rolls_back_when_audit_write_fails(self, _log_action):
        self.client.force_login(self.manager)
        with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
            self.client.post(
                reverse("accounts:account_create"),
                {
                    "email": "unaudited@example.com",
                    "first_name": "Unaudited",
                    "last_name": "User",
                    "phone": "",
                    "role": self.student_role.pk,
                    "is_active": "on",
                    "password1": "AnotherPass123!",
                    "password2": "AnotherPass123!",
                },
            )
        self.assertFalse(User.objects.filter(email="unaudited@example.com").exists())
