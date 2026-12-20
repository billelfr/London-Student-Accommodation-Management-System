"""Task P3-03: the application completeness matrix.

Each rule in `APPLICATION_COMPLETENESS` gets a test that builds an otherwise
complete file, breaks that one rule, and asserts the rule's own message comes
back. `RuleCoverageTests` fails if a rule is ever added without one.
"""

from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.accounts.models import Role

from .models import AcademicPeriod, ApplicationStatus, CheckStatus, Document, DocumentType
from .services import (
    APPLICATION_COMPLETENESS,
    REQUIRED_APPLICATION_DOCUMENTS,
    add_application_choice,
    attach_guarantor_to_application,
    completeness_report,
    create_application,
    create_guarantor,
    register_student,
    upload_document,
    validate_application_completeness,
)

User = get_user_model()

# Every rule in the matrix, and the test that proves it blocks a file.
# `RuleCoverageTests` checks both halves: that no rule is missing from this
# map, and that each test named here really exists.
RULE_COVERAGE = {
    "academic_period_set": "SubmissionRuleTests.test_the_academic_period_must_be_chosen",
    "stay_within_academic_period": (
        "SubmissionRuleTests.test_the_stay_must_overlap_the_academic_period"
    ),
    "at_least_one_choice": "SubmissionRuleTests.test_at_least_one_choice_is_required",
    "choice_ranks_contiguous": (
        "SubmissionRuleTests.test_choice_ranks_must_start_at_one_with_no_gaps"
    ),
    "required_documents_uploaded": (
        "SubmissionRuleTests.test_both_required_documents_must_be_uploaded"
    ),
    "at_least_one_guarantor": "SubmissionRuleTests.test_a_guarantor_must_be_linked",
    "guarantors_have_identity_documents": (
        "SubmissionRuleTests.test_a_linked_guarantor_needs_an_identity_document"
    ),
    "required_documents_accepted": (
        "AcceptanceRuleTests.test_every_required_document_must_be_accepted"
    ),
    "guarantor_check_accepted": (
        "AcceptanceRuleTests.test_a_guarantor_check_must_be_accepted"
    ),
}


def message_for(code):
    return next(
        rule.message for rule in APPLICATION_COMPLETENESS if rule.code == code
    )


class CompletenessBaseTests(TestCase):
    def setUp(self):
        self.student = register_student(
            email="complete@example.com",
            password="StrongPass123!",
            first_name="Clara",
            last_name="Okafor",
        )
        officer_role, _ = Role.objects.get_or_create(name="accommodation_officer")
        self.officer = User.objects.create_user(
            email="complete-officer@example.com",
            password="StrongPass123!",
            role=officer_role,
        )
        self.period = AcademicPeriod.objects.create(
            name="2026/27", start_date=date(2026, 9, 1), end_date=date(2027, 6, 30)
        )
        from apps.properties.models import AccommodationType

        self.room_type = AccommodationType.objects.create(name="Studio", capacity=1)
        self.guarantor = create_guarantor(self.student, full_name="Chidi Okafor")

    def build(
        self,
        *,
        academic_period=True,
        arrival=date(2026, 9, 15),
        end=date(2027, 6, 15),
        ranks=(1,),
        documents=REQUIRED_APPLICATION_DOCUMENTS,
        link_guarantor=True,
        guarantor_id_document=True,
    ):
        """A complete application, minus whatever the caller switches off."""
        application = create_application(
            self.student,
            academic_period=self.period if academic_period else None,
            arrival_date=arrival,
            end_date=end,
        )
        for rank in ranks:
            add_application_choice(application, choice_rank=rank, type=self.room_type)
        for doc_type in documents:
            upload_document(
                self.student,
                uploaded_file=SimpleUploadedFile(f"{doc_type}.pdf", b"%PDF-1.4"),
                doc_type=doc_type,
                application=application,
            )
        if link_guarantor:
            attach_guarantor_to_application(application, self.guarantor)
        if guarantor_id_document:
            upload_document(
                self.student,
                uploaded_file=SimpleUploadedFile("guarantor-id.pdf", b"%PDF-1.4"),
                doc_type=DocumentType.GUARANTOR_ID,
                guarantor=self.guarantor,
            )
        return application

    def accept_the_checks(self, application):
        application.documents.filter(
            doc_type__in=REQUIRED_APPLICATION_DOCUMENTS
        ).update(status=CheckStatus.ACCEPTED)
        application.guarantor_checks.update(status=CheckStatus.ACCEPTED)

    def assertBlocks(self, application, code, *, target_status):
        with self.assertRaises(ValidationError) as caught:
            validate_application_completeness(
                application, target_status=target_status
            )
        self.assertIn(message_for(code), caught.exception.messages)

    def assertComplete(self, application, *, target_status):
        validate_application_completeness(application, target_status=target_status)


class SubmissionRuleTests(CompletenessBaseTests):
    TARGET = ApplicationStatus.SUBMITTED

    def test_a_complete_file_passes(self):
        self.assertComplete(self.build(), target_status=self.TARGET)

    def test_the_academic_period_must_be_chosen(self):
        self.assertBlocks(
            self.build(academic_period=False),
            "academic_period_set",
            target_status=self.TARGET,
        )

    def test_the_stay_must_overlap_the_academic_period(self):
        application = self.build(
            arrival=date(2027, 8, 1), end=date(2027, 9, 1)
        )
        self.assertBlocks(
            application, "stay_within_academic_period", target_status=self.TARGET
        )

    def test_a_stay_that_overlaps_by_one_day_is_accepted(self):
        # Half-open [arrival, end): ending on 2 September overlaps a period
        # that starts on 1 September.
        application = self.build(arrival=date(2026, 6, 1), end=date(2026, 9, 2))
        self.assertComplete(application, target_status=self.TARGET)

    def test_at_least_one_choice_is_required(self):
        self.assertBlocks(
            self.build(ranks=()), "at_least_one_choice", target_status=self.TARGET
        )

    def test_choice_ranks_must_start_at_one_with_no_gaps(self):
        self.assertBlocks(
            self.build(ranks=(1, 3)),
            "choice_ranks_contiguous",
            target_status=self.TARGET,
        )

    def test_three_ranked_choices_are_accepted(self):
        self.assertComplete(self.build(ranks=(1, 2, 3)), target_status=self.TARGET)

    def test_both_required_documents_must_be_uploaded(self):
        for missing in REQUIRED_APPLICATION_DOCUMENTS:
            with self.subTest(missing=missing):
                remaining = tuple(
                    doc
                    for doc in REQUIRED_APPLICATION_DOCUMENTS
                    if doc != missing
                )
                self.assertBlocks(
                    self.build(documents=remaining),
                    "required_documents_uploaded",
                    target_status=self.TARGET,
                )

    def test_a_rejected_document_does_not_satisfy_the_requirement(self):
        application = self.build()
        application.documents.filter(doc_type=DocumentType.PASSPORT).update(
            status=CheckStatus.REJECTED
        )
        self.assertBlocks(
            application, "required_documents_uploaded", target_status=self.TARGET
        )

    def test_a_document_still_pending_does_satisfy_submission(self):
        # Submission only needs the paperwork to be there; the officer's
        # verdict is what gates acceptance, not submission.
        application = self.build()
        self.assertEqual(
            application.documents.filter(status=CheckStatus.PENDING).count(),
            len(REQUIRED_APPLICATION_DOCUMENTS),
        )
        self.assertComplete(application, target_status=self.TARGET)

    def test_a_guarantor_must_be_linked(self):
        self.assertBlocks(
            self.build(link_guarantor=False),
            "at_least_one_guarantor",
            target_status=self.TARGET,
        )

    def test_a_linked_guarantor_needs_an_identity_document(self):
        self.assertBlocks(
            self.build(guarantor_id_document=False),
            "guarantors_have_identity_documents",
            target_status=self.TARGET,
        )

    def test_a_second_guarantor_without_a_document_blocks_the_file(self):
        application = self.build()
        second = create_guarantor(self.student, full_name="Ada Okafor")
        attach_guarantor_to_application(application, second)
        self.assertBlocks(
            application,
            "guarantors_have_identity_documents",
            target_status=self.TARGET,
        )

    def test_every_unmet_rule_is_reported_at_once(self):
        application = self.build(
            academic_period=False,
            ranks=(),
            documents=(),
            link_guarantor=False,
            guarantor_id_document=False,
        )
        with self.assertRaises(ValidationError) as caught:
            validate_application_completeness(
                application, target_status=self.TARGET
            )
        self.assertEqual(len(caught.exception.messages), 4)

    def test_acceptance_only_rules_do_not_gate_submission(self):
        # Nothing has been reviewed yet, and that must not stop a submission.
        application = self.build()
        self.assertComplete(application, target_status=self.TARGET)


class AcceptanceRuleTests(CompletenessBaseTests):
    TARGET = ApplicationStatus.ACCEPTED

    def test_a_reviewed_file_passes(self):
        application = self.build()
        self.accept_the_checks(application)
        self.assertComplete(application, target_status=self.TARGET)

    def test_every_required_document_must_be_accepted(self):
        application = self.build()
        self.accept_the_checks(application)
        application.documents.filter(doc_type=DocumentType.PASSPORT).update(
            status=CheckStatus.PENDING
        )
        self.assertBlocks(
            application, "required_documents_accepted", target_status=self.TARGET
        )

    def test_a_guarantor_check_must_be_accepted(self):
        application = self.build()
        self.accept_the_checks(application)
        application.guarantor_checks.update(status=CheckStatus.MORE_INFO)
        self.assertBlocks(
            application, "guarantor_check_accepted", target_status=self.TARGET
        )

    def test_one_accepted_guarantor_is_enough_when_two_are_linked(self):
        application = self.build()
        second = create_guarantor(self.student, full_name="Ada Okafor")
        attach_guarantor_to_application(application, second)
        upload_document(
            self.student,
            uploaded_file=SimpleUploadedFile("ada-id.pdf", b"%PDF-1.4"),
            doc_type=DocumentType.GUARANTOR_ID,
            guarantor=second,
        )
        self.accept_the_checks(application)
        application.guarantor_checks.filter(guarantor=second).update(
            status=CheckStatus.REJECTED
        )
        self.assertComplete(application, target_status=self.TARGET)

    def test_acceptance_also_applies_the_submission_rules(self):
        application = self.build(ranks=())
        self.accept_the_checks(application)
        self.assertBlocks(
            application, "at_least_one_choice", target_status=self.TARGET
        )


class CompletenessReportTests(CompletenessBaseTests):
    def test_the_report_lists_the_rules_for_the_stage(self):
        application = self.build(link_guarantor=False)
        report = completeness_report(application)
        by_code = {item["code"]: item["satisfied"] for item in report}
        self.assertFalse(by_code["at_least_one_guarantor"])
        self.assertTrue(by_code["at_least_one_choice"])
        self.assertNotIn("required_documents_accepted", by_code)

    def test_the_acceptance_report_is_longer_than_the_submission_report(self):
        application = self.build()
        self.assertGreater(
            len(
                completeness_report(
                    application, target_status=ApplicationStatus.ACCEPTED
                )
            ),
            len(completeness_report(application)),
        )

    def test_a_complete_file_reports_every_rule_satisfied(self):
        application = self.build()
        self.accept_the_checks(application)
        report = completeness_report(
            application, target_status=ApplicationStatus.ACCEPTED
        )
        self.assertTrue(all(item["satisfied"] for item in report))


class RuleCoverageTests(TestCase):
    def test_every_completeness_rule_is_named_in_the_coverage_map(self):
        """Adding a rule without a test should fail the build."""
        declared = {rule.code for rule in APPLICATION_COMPLETENESS}
        self.assertEqual(
            declared - set(RULE_COVERAGE),
            set(),
            msg="these completeness rules have no test that they block a file",
        )

    def test_the_coverage_map_does_not_name_rules_that_are_gone(self):
        declared = {rule.code for rule in APPLICATION_COMPLETENESS}
        self.assertEqual(set(RULE_COVERAGE) - declared, set())

    def test_every_test_named_in_the_coverage_map_exists(self):
        import sys

        module = sys.modules[__name__]
        for code, path in RULE_COVERAGE.items():
            class_name, method_name = path.split(".")
            with self.subTest(code=code):
                test_class = getattr(module, class_name, None)
                self.assertIsNotNone(test_class, msg=f"no class {class_name}")
                self.assertTrue(
                    hasattr(test_class, method_name),
                    msg=f"{path} does not exist",
                )

    def test_rule_codes_are_unique(self):
        codes = [rule.code for rule in APPLICATION_COMPLETENESS]
        self.assertEqual(len(codes), len(set(codes)))

    def test_every_rule_gates_at_least_one_status(self):
        for rule in APPLICATION_COMPLETENESS:
            self.assertTrue(rule.applies_to, msg=rule.code)


class DocumentTypeTests(CompletenessBaseTests):
    def test_an_unknown_document_type_is_refused(self):
        application = self.build()
        with self.assertRaises(ValidationError):
            upload_document(
                self.student,
                uploaded_file=SimpleUploadedFile("x.pdf", b"%PDF-1.4"),
                doc_type="passeport",
                application=application,
            )

    def test_the_database_also_refuses_an_unknown_document_type(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Document.objects.create(
                    student=self.student,
                    doc_type="whatever",
                    file_path="docs/x.pdf",
                )
