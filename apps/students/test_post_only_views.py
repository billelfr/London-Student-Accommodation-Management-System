from django.test import TestCase
from django.urls import reverse

from .services import register_student


class PostOnlyViewsTests(TestCase):
    POST_ONLY_VIEWS = [
        ("students:application_add_choice", {"pk": 1}),
        ("students:application_remove_choice", {"pk": 1, "choice_pk": 1}),
        ("students:application_attach_guarantor", {"pk": 1}),
        ("students:application_upload_document", {"pk": 1}),
        ("students:application_submit", {"pk": 1}),
        ("students:application_withdraw", {"pk": 1}),
    ]

    def setUp(self):
        student = register_student(
            email="postonly@example.com",
            password="StrongPass123!",
            first_name="Post",
            last_name="Only",
            phone="0123456789",
        )
        self.client.force_login(student.user)

    def test_get_is_rejected(self):
        for name, kwargs in self.POST_ONLY_VIEWS:
            with self.subTest(view=name):
                response = self.client.get(reverse(name, kwargs=kwargs))
                self.assertEqual(response.status_code, 405)

    def test_post_is_not_blocked_by_the_decorator(self):
        # The application doesn't exist, so a POST gets through the decorator
        # and reaches get_object_or_404, which returns 404 (not 405).
        for name, kwargs in self.POST_ONLY_VIEWS:
            with self.subTest(view=name):
                response = self.client.post(reverse(name, kwargs=kwargs))
                self.assertEqual(response.status_code, 404)
