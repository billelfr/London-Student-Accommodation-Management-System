from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Role


User = get_user_model()


class LandingPageTests(TestCase):
    def test_anonymous_home_renders_landing_page(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/landing.html")
        self.assertTemplateUsed(response, "layouts/public.html")
        self.assertContains(response, "A calm place to settle into student life in London.")
        self.assertContains(response, 'id="who-we-are"')
        self.assertContains(response, 'id="residences"')
        self.assertContains(response, 'id="how-it-works"')
        self.assertContains(response, 'id="qa"')
        self.assertContains(response, f'href="{reverse("login")}"')
        self.assertContains(response, f'href="{reverse("students:signup")}"')
        self.assertContains(response, "data-accordion-trigger")

    def test_authenticated_home_still_renders_dashboard(self):
        role = Role.objects.create(name="student")
        user = User.objects.create_user(
            email="landing-student@example.com",
            password="StrongPass123!",
            role=role,
        )
        self.client.force_login(user)
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/home.html")
        self.assertTemplateNotUsed(response, "accounts/landing.html")
