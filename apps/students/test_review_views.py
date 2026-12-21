import shutil
import tempfile
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role
from apps.operations.models import AuditLog

from .models import AcademicPeriod, ApplicationGuarantor, CheckStatus, DocumentType
from .services import (
    attach_guarantor_to_application,
    create_application,
    create_guarantor,
    register_student,
    upload_document,
)


User = get_user_model()


def message_texts(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


class StaffReviewViewsTests(TestCase):
    def setUp(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)

        self.student = register_student(
            email="review.student@example.com",
            password="StrongPass123!",
            first_name="Rita",
            last_name="Review",
        )
        role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="review.officer@example.com",
            password="StrongPass123!",
            role=role,
        )
        period = AcademicPeriod.objects.create(
            name="2026/27",
            start_date=date(2026, 9, 1),
            end_date=date(2027, 6, 30),
        )
        self.application = create_application(
            self.student,
            academic_period=period,
            arrival_date=date(2026, 9, 15),
            end_date=date(2027, 6, 15),
        )
        guarantor = create_guarantor(
            self.student,
            full_name="Tom Review",
            relationship="Father",
            email="tom.review@example.com",
        )
        attach_guarantor_to_application(self.application, guarantor)
        self.link = ApplicationGuarantor.objects.get(
            application=self.application, guarantor=guarantor
        )
        upload_document(
            self.student,
            uploaded_file=SimpleUploadedFile(
                "passport.pdf", b"%PDF-1.4 test", content_type="application/pdf"
            ),
            doc_type=DocumentType.PASSPORT,
            application=self.application,
        )
        self.document = self.application.documents.get()
        self.detail_url = reverse(
            "students:staff_application_detail", kwargs={"pk": self.application.pk}
        )
        self.document_url = reverse(
            "students:staff_review_document", kwargs={"pk": self.document.pk}
        )
        self.guarantor_url = reverse(
            "students:staff_review_guarantor", kwargs={"pk": self.link.pk}
        )
        self.valid_status = CheckStatus.values[0]
        self.client.force_login(self.officer)

    # --- document review ---

    def test_document_review_get_is_rejected(self):
        response = self.client.get(self.document_url)
        self.assertEqual(response.status_code, 405)

    def test_document_review_invalid_status_shows_error(self):
        response = self.client.post(self.document_url, {"status": "not-a-status"})
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn("Please choose a valid review status.", message_texts(response))

    def test_document_review_service_error_is_shown_not_raised(self):
        with patch(
            "apps.students.views.review_document",
            side_effect=ValidationError("Cannot review this document."),
        ):
            response = self.client.post(
                self.document_url, {"status": self.valid_status}
            )
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn("Cannot review this document.", message_texts(response))

    def test_document_review_success_calls_service(self):
        with patch("apps.students.views.review_document") as review:
            response = self.client.post(
                self.document_url, {"status": self.valid_status}
            )
        review.assert_called_once()
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn("Document status updated.", message_texts(response))

    def test_document_upload_and_review_record_actor_action_object_and_time(self):
        uploaded = AuditLog.objects.get(
            action="document_uploaded",
            entity="students.document",
            entity_id=self.document.pk,
        )
        self.assertEqual(uploaded.user, self.student.user)
        self.assertIsNotNone(uploaded.created_at)

        response = self.client.post(
            self.document_url, {"status": CheckStatus.ACCEPTED}
        )
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        reviewed = AuditLog.objects.get(
            action=f"document_{CheckStatus.ACCEPTED}",
            entity="students.document",
            entity_id=self.document.pk,
        )
        self.assertEqual(reviewed.user, self.officer)
        self.assertIsNotNone(reviewed.created_at)

    # --- guarantor review ---

    def test_guarantor_review_get_is_rejected(self):
        response = self.client.get(self.guarantor_url)
        self.assertEqual(response.status_code, 405)

    def test_guarantor_review_invalid_status_shows_error(self):
        response = self.client.post(self.guarantor_url, {"status": "not-a-status"})
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn("Please choose a valid review status.", message_texts(response))

    def test_guarantor_review_service_error_is_shown_not_raised(self):
        with patch(
            "apps.students.views.review_application_guarantor",
            side_effect=ValidationError("Cannot review this guarantor."),
        ):
            response = self.client.post(
                self.guarantor_url, {"status": self.valid_status}
            )
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn("Cannot review this guarantor.", message_texts(response))

    def test_guarantor_review_success_calls_service(self):
        with patch("apps.students.views.review_application_guarantor") as review:
            response = self.client.post(
                self.guarantor_url, {"status": self.valid_status}
            )
        review.assert_called_once()
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn("Guarantor check updated.", message_texts(response))
