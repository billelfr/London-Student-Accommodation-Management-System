from django.test import TestCase
from django.urls import reverse

from .services import register_student

SIGNUP = "students:signup"
FIELDS = ("first_name", "last_name", "email", "phone", "password1", "password2")


def valid_data(**changes):
    data = {
        "first_name": "Alice",
        "last_name": "Smith",
        "email": "alice.new@example.com",
        "phone": "",
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
    }
    data.update(changes)
    return data


class SignupPageTests(TestCase):
    def test_page_uses_the_auth_layout(self):
        response = self.client.get(reverse(SIGNUP))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "layouts/auth.html")
        self.assertTemplateUsed(response, "students/signup.html")

    def test_page_shows_the_six_fields_and_a_csrf_token(self):
        response = self.client.get(reverse(SIGNUP))
        for name in FIELDS:
            self.assertContains(response, f'name="{name}"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_phone_is_marked_optional(self):
        self.assertContains(self.client.get(reverse(SIGNUP)), "Phone (optional)")

    def test_page_title_and_submit_button(self):
        response = self.client.get(reverse(SIGNUP))
        self.assertContains(response, "Create your student account")
        self.assertContains(response, 'type="submit">Create account</button>')

    def test_page_links_to_login(self):
        response = self.client.get(reverse(SIGNUP))
        self.assertContains(response, f'href="{reverse("login")}">Login</a>')

    def test_duplicate_email_is_reported_under_the_email_field(self):
        register_student(
            email="taken@example.com",
            password="StrongPass123!",
            first_name="Tom",
            last_name="Taken",
        )
        response = self.client.post(
            reverse(SIGNUP), valid_data(email="Taken@Example.com")
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertContains(response, "has-error")
        self.assertContains(response, 'role="alert"')

    def test_mismatched_passwords_are_reported_under_the_confirmation_field(self):
        response = self.client.post(
            reverse(SIGNUP), valid_data(password2="Different123!")
        )
        self.assertContains(response, "do not match")
        self.assertContains(response, "has-error")

    def test_entered_values_are_kept_after_an_error(self):
        response = self.client.post(
            reverse(SIGNUP), valid_data(first_name="Alicia", password2="Different123!")
        )
        self.assertContains(response, 'value="Alicia"')
        self.assertNotContains(response, "Different123!")