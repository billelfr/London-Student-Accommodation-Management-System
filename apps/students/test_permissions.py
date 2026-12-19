from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role

from .services import register_student


User = get_user_model()

STAFF_ROLE_NAMES = ("accommodation_officer", "residence_manager", "manager")

STUDENT_URLS = [
    ("students:profile", {}),
    ("students:profile_edit", {}),
    ("students:guarantor_list", {}),
    ("students:guarantor_create", {}),
    ("students:guarantor_edit", {"pk": 1}),
    ("students:guarantor_delete", {"pk": 1}),
    ("students:application_list", {}),
    ("students:application_create", {}),
    ("students:application_detail", {"pk": 1}),
    ("students:application_edit", {"pk": 1}),
    ("students:application_add_choice", {"pk": 1}),
    ("students:application_remove_choice", {"pk": 1, "choice_pk": 1}),
    ("students:application_attach_guarantor", {"pk": 1}),
    ("students:application_upload_document", {"pk": 1}),
    ("students:application_submit", {"pk": 1}),
    ("students:application_withdraw", {"pk": 1}),
]

STAFF_URLS = [
    ("students:student_list", {}),
    ("students:staff_application_list", {}),
    ("students:staff_application_detail", {"pk": 1}),
    ("students:staff_review_document", {"pk": 1}),
    ("students:staff_review_guarantor", {"pk": 1}),
]


def make_staff_user(role_name, n=1):
    role, _ = Role.objects.get_or_create(name=role_name)
    return User.objects.create_user(
        email=f"{role_name}{n}@example.com",
        password="StrongPass123!",
        role=role,
    )


class AnonymousAccessTests(TestCase):
    def test_anonymous_user_is_sent_to_login(self):
        login_url = resolve_url(settings.LOGIN_URL)
        for name, kwargs in STUDENT_URLS + STAFF_URLS:
            with self.subTest(view=name):
                response = self.client.get(reverse(name, kwargs=kwargs))
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(login_url))


class StudentRoleTests(TestCase):
    def setUp(self):
        student = register_student(
            email="perm.student@example.com",
            password="StrongPass123!",
            first_name="Perm",
            last_name="Student",
            phone="0123456789",
        )
        self.client.force_login(student.user)

    def test_student_is_refused_on_every_staff_url(self):
        for name, kwargs in STAFF_URLS:
            with self.subTest(view=name):
                response = self.client.get(reverse(name, kwargs=kwargs))
                self.assertEqual(response.status_code, 403)


class StaffRoleTests(TestCase):
    def test_every_staff_role_is_refused_on_student_urls(self):
        for n, role_name in enumerate(STAFF_ROLE_NAMES):
            self.client.force_login(make_staff_user(role_name, n))
            for name, kwargs in STUDENT_URLS:
                with self.subTest(role=role_name, view=name):
                    response = self.client.get(reverse(name, kwargs=kwargs))
                    self.assertEqual(response.status_code, 403)

    def test_staff_can_open_the_staff_lists(self):
        for n, role_name in enumerate(STAFF_ROLE_NAMES):
            self.client.force_login(make_staff_user(role_name, n))
            for name in ("students:student_list", "students:staff_application_list"):
                with self.subTest(role=role_name, view=name):
                    response = self.client.get(reverse(name))
                    self.assertEqual(response.status_code, 200)
