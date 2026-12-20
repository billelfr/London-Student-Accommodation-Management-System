"""Shared fixtures for the P3-03 completeness and transition tests.

Submitting an application now has to satisfy the whole completeness matrix, so
most tests need a file that is complete apart from the one thing they are
actually about. These helpers build that file.
"""

from django.core.files.uploadedfile import SimpleUploadedFile

from .models import ApplicationStatus, CheckStatus, DocumentType
from .services import (
    attach_guarantor_to_application,
    transition_application,
    upload_document,
)


def upload(student, doc_type, *, application=None, guarantor=None):
    return upload_document(
        student,
        uploaded_file=SimpleUploadedFile(f"{doc_type}.pdf", b"%PDF-1.4 test"),
        doc_type=doc_type,
        application=application,
        guarantor=guarantor,
    )


def make_submittable(application, *, guarantor):
    """Satisfy every submission rule except the accommodation choices.

    Choices are left to the caller because their rank is what several tests
    vary. Everything else -- both required documents, a linked guarantor and
    that guarantor's identity document -- is in place.
    """
    student = application.student
    upload(student, DocumentType.PASSPORT, application=application)
    upload(student, DocumentType.PROOF_OF_ENROLMENT, application=application)
    attach_guarantor_to_application(application, guarantor)
    upload(student, DocumentType.GUARANTOR_ID, guarantor=guarantor)
    return application


def make_acceptable(application, *, officer):
    """Satisfy the extra rules that gate acceptance: accepted checks."""
    application.documents.filter(
        doc_type__in=(DocumentType.PASSPORT, DocumentType.PROOF_OF_ENROLMENT)
    ).update(status=CheckStatus.ACCEPTED)
    application.guarantor_checks.update(status=CheckStatus.ACCEPTED)
    return application


def take_under_review(application, *, officer):
    """The step the transition table requires before any decision."""
    return transition_application(
        application,
        target_status=ApplicationStatus.UNDER_REVIEW,
        actor=officer,
    )
