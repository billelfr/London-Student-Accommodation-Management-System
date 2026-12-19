from django.test import SimpleTestCase

from .forms import ApplicationDecisionForm
from .models import ApplicationStatus


class ApplicationDecisionFormTests(SimpleTestCase):
    def test_rejection_without_reason_is_invalid(self):
        form = ApplicationDecisionForm(
            data={"status": ApplicationStatus.REJECTED, "decision_reason": ""}
        )
        self.assertFalse(form.is_valid())
        self.assertIn("decision_reason", form.errors)

    def test_rejection_with_only_spaces_is_invalid(self):
        form = ApplicationDecisionForm(
            data={"status": ApplicationStatus.REJECTED, "decision_reason": "   "}
        )
        self.assertFalse(form.is_valid())
        self.assertIn("decision_reason", form.errors)

    def test_rejection_with_reason_is_valid(self):
        form = ApplicationDecisionForm(
            data={
                "status": ApplicationStatus.REJECTED,
                "decision_reason": "  Missing proof of enrolment.  ",
            }
        )
        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.cleaned_data["decision_reason"],
            "Missing proof of enrolment.",
        )

    def test_acceptance_without_reason_is_valid(self):
        form = ApplicationDecisionForm(
            data={"status": ApplicationStatus.ACCEPTED, "decision_reason": ""}
        )
        self.assertTrue(form.is_valid())
