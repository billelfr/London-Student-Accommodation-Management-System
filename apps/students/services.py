import os
import uuid
from dataclasses import dataclass
from typing import Callable

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.services import log_action, notify
from apps.bookings.models import BookingStatus

from .models import (
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    CheckStatus,
    Document,
    DocumentType,
    Guarantor,
    Student,
)


STUDENT_ROLE_NAME = "student"

STAFF_ROLE_NAMES = ("accommodation_officer", "residence_manager", "manager")

PROFILE_FIELDS = (
    "university",
    "academic_period",
    "current_address",
    "student_number",
    "course",
    "study_level",
    "course_start_date",
    "intended_arrival_date",
    "emergency_name",
    "emergency_phone",
    "emergency_relation",
)

GUARANTOR_FIELDS = (
    "full_name",
    "relationship",
    "address",
    "email",
    "phone",
)

EDITABLE_APPLICATION_STATUSES = (
    ApplicationStatus.DRAFT,
    ApplicationStatus.INCOMPLETE,
)

# --------------------------------------------------------------------------
# Task P3-03: the application transition table
#
# This dictionary is the single authority on application status changes; it is
# the table published in docs/students-validation.md section 6. Every status
# change must go through `transition_application`, which reads it. Nothing else
# in the project may assign to `Application.status`.
#
# Note that `submitted` does not reach a decision directly: an officer takes
# the application `under_review` first, so "nobody looked at it" and "someone
# looked at it" are distinguishable states in the pipeline reports (P4-02).
# --------------------------------------------------------------------------
APPLICATION_TRANSITIONS = {
    ApplicationStatus.DRAFT: (
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.WITHDRAWN,
    ),
    ApplicationStatus.SUBMITTED: (
        ApplicationStatus.UNDER_REVIEW,
        ApplicationStatus.INCOMPLETE,
        ApplicationStatus.WITHDRAWN,
    ),
    ApplicationStatus.INCOMPLETE: (
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.WITHDRAWN,
    ),
    ApplicationStatus.UNDER_REVIEW: (
        ApplicationStatus.ACCEPTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WAIT_LISTED,
        ApplicationStatus.INCOMPLETE,
        ApplicationStatus.WITHDRAWN,
    ),
    ApplicationStatus.WAIT_LISTED: (
        ApplicationStatus.ACCEPTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
    ),
    ApplicationStatus.ACCEPTED: (ApplicationStatus.WITHDRAWN,),
    ApplicationStatus.REJECTED: (),
    ApplicationStatus.WITHDRAWN: (),
}

# Who may drive a transition. A student owns the two that express their own
# intent; everything else is an officer decision. Views still carry
# `role_required`; this is the service-level guard behind them.
STUDENT_TRANSITIONS = (
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.WITHDRAWN,
)

STAFF_TRANSITIONS = (
    ApplicationStatus.UNDER_REVIEW,
    ApplicationStatus.INCOMPLETE,
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WAIT_LISTED,
)

# Field rules per status, from section 6 of docs/students-validation.md.
DECISION_STATUSES = (
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WAIT_LISTED,
)

# A refusal keeps its reason (the brief), and "incomplete" is useless to the
# student unless it says what is missing.
REASON_REQUIRED_STATUSES = (
    ApplicationStatus.REJECTED,
    ApplicationStatus.INCOMPLETE,
)

# Statuses the completeness matrix gates. Everything else is reachable without
# a file being complete -- a student may always withdraw, and an officer must
# always be able to reject or mark an application incomplete.
COMPLETENESS_GATED_STATUSES = (
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.ACCEPTED,
)

# Kept for the staff decision form, which offers these as decision outcomes.
STAFF_DECISION_STATUSES = STAFF_TRANSITIONS

# --------------------------------------------------------------------------
# Task P3-03: the completeness matrix
#
# Each rule is a row; `applies_to` is the column. A rule gates the statuses it
# lists, so the requirements tighten as the application advances: a file must
# carry its documents to be submitted, and those documents must have been
# accepted by an officer before the application itself can be accepted.
# --------------------------------------------------------------------------
REQUIRED_APPLICATION_DOCUMENTS = (
    DocumentType.PASSPORT,
    DocumentType.PROOF_OF_ENROLMENT,
)

REQUIRED_GUARANTOR_DOCUMENTS = (DocumentType.GUARANTOR_ID,)


@dataclass(frozen=True)
class CompletenessRule:
    code: str
    message: str
    applies_to: tuple
    check: Callable[[Application], bool]


def _has_academic_period(application):
    return application.academic_period_id is not None


def _stay_falls_in_academic_period(application):
    period = application.academic_period
    if period is None:
        return True  # reported by ACADEMIC_PERIOD_SET; do not report it twice
    # Half-open [arrival, end), matching the availability contract so the two
    # cannot disagree about the final day of a stay.
    return (
        application.arrival_date < period.end_date
        and application.end_date > period.start_date
    )


def _has_a_choice(application):
    return application.choices.exists()


def _choice_ranks_are_contiguous(application):
    ranks = sorted(application.choices.values_list("choice_rank", flat=True))
    return ranks == list(range(1, len(ranks) + 1))


def _required_documents_are_uploaded(application):
    present = set(
        application.documents.exclude(status=CheckStatus.REJECTED).values_list(
            "doc_type", flat=True
        )
    )
    return set(REQUIRED_APPLICATION_DOCUMENTS).issubset(present)


def _required_documents_are_accepted(application):
    accepted = set(
        application.documents.filter(status=CheckStatus.ACCEPTED).values_list(
            "doc_type", flat=True
        )
    )
    return set(REQUIRED_APPLICATION_DOCUMENTS).issubset(accepted)


def _has_a_guarantor(application):
    return application.guarantor_checks.exists()


def _guarantors_have_identity_documents(application):
    guarantor_ids = application.guarantor_checks.values_list("guarantor_id", flat=True)
    for guarantor_id in guarantor_ids:
        has_documents = (
            Document.objects.filter(
                guarantor_id=guarantor_id,
                doc_type__in=REQUIRED_GUARANTOR_DOCUMENTS,
            )
            .exclude(status=CheckStatus.REJECTED)
            .exists()
        )
        if not has_documents:
            return False
    return True


def _a_guarantor_check_is_accepted(application):
    return application.guarantor_checks.filter(status=CheckStatus.ACCEPTED).exists()


_SUBMISSION = (ApplicationStatus.SUBMITTED, ApplicationStatus.ACCEPTED)
_ACCEPTANCE = (ApplicationStatus.ACCEPTED,)

APPLICATION_COMPLETENESS = (
    CompletenessRule(
        code="academic_period_set",
        message="Choose the academic period the application is for.",
        applies_to=_SUBMISSION,
        check=_has_academic_period,
    ),
    CompletenessRule(
        code="stay_within_academic_period",
        message=(
            "The arrival and end dates must overlap the academic period you "
            "selected."
        ),
        applies_to=_SUBMISSION,
        check=_stay_falls_in_academic_period,
    ),
    CompletenessRule(
        code="at_least_one_choice",
        message="Add at least one accommodation choice before submitting.",
        applies_to=_SUBMISSION,
        check=_has_a_choice,
    ),
    CompletenessRule(
        code="choice_ranks_contiguous",
        message="Accommodation choices must be ranked 1, 2, 3 with no gaps.",
        applies_to=_SUBMISSION,
        check=_choice_ranks_are_contiguous,
    ),
    CompletenessRule(
        code="required_documents_uploaded",
        message=(
            "Upload a passport or national ID and a proof of enrolment, and "
            "replace any document that was rejected."
        ),
        applies_to=_SUBMISSION,
        check=_required_documents_are_uploaded,
    ),
    CompletenessRule(
        code="at_least_one_guarantor",
        message="Link at least one guarantor to the application.",
        applies_to=_SUBMISSION,
        check=_has_a_guarantor,
    ),
    CompletenessRule(
        code="guarantors_have_identity_documents",
        message="Every linked guarantor needs an identity document.",
        applies_to=_SUBMISSION,
        check=_guarantors_have_identity_documents,
    ),
    CompletenessRule(
        code="required_documents_accepted",
        message=(
            "The passport or national ID and the proof of enrolment must both "
            "be accepted before the application can be accepted."
        ),
        applies_to=_ACCEPTANCE,
        check=_required_documents_are_accepted,
    ),
    CompletenessRule(
        code="guarantor_check_accepted",
        message=(
            "At least one guarantor check must be accepted before the "
            "application can be accepted."
        ),
        applies_to=_ACCEPTANCE,
        check=_a_guarantor_check_is_accepted,
    ),
)


def validate_application_completeness(
    application, *, target_status=ApplicationStatus.SUBMITTED
):
    """Raise `ValidationError` unless the file satisfies the rules for a status.

    Every failing rule is reported at once rather than one per attempt, so a
    student fixes the whole file in one pass instead of discovering the next
    missing item after each save.
    """
    failures = [
        rule.message
        for rule in APPLICATION_COMPLETENESS
        if target_status in rule.applies_to and not rule.check(application)
    ]
    if failures:
        raise ValidationError(failures)


def completeness_report(application, *, target_status=ApplicationStatus.SUBMITTED):
    """The matrix as a checklist, for the application detail page."""
    return [
        {"code": rule.code, "message": rule.message, "satisfied": rule.check(application)}
        for rule in APPLICATION_COMPLETENESS
        if target_status in rule.applies_to
    ]


@transaction.atomic
def register_student(*, email, password, first_name, last_name, phone=""):
    User = get_user_model()
    role, _ = Role.objects.get_or_create(name=STUDENT_ROLE_NAME)
    user = User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        role=role,
    )
    student = Student.objects.create(user=user)
    log_action(user, "student_registered", student)
    return student


def get_or_create_student_profile(user):
    student, _ = Student.objects.get_or_create(user=user)
    return student


@transaction.atomic
def update_student_profile(student, *, user_data=None, profile_data=None):
    if user_data:
        user = student.user
        for field in ("first_name", "last_name", "phone"):
            if field in user_data:
                setattr(user, field, user_data[field])
        user.save(update_fields=["first_name", "last_name", "phone"])

    if profile_data:
        changed_fields = []
        for field in PROFILE_FIELDS:
            if field in profile_data:
                setattr(student, field, profile_data[field])
                changed_fields.append(field)
        if changed_fields:
            student.save(update_fields=changed_fields)

    log_action(student.user, "student_profile_updated", student)
    return student


@transaction.atomic
def create_guarantor(student, **data):
    cleaned = {field: data.get(field, "") for field in GUARANTOR_FIELDS}
    guarantor = Guarantor.objects.create(student=student, **cleaned)
    log_action(student.user, "guarantor_created", guarantor)
    return guarantor


@transaction.atomic
def update_guarantor(guarantor, **data):
    changed_fields = []
    for field in GUARANTOR_FIELDS:
        if field in data:
            setattr(guarantor, field, data[field])
            changed_fields.append(field)
    if changed_fields:
        guarantor.save(update_fields=changed_fields)
    log_action(guarantor.student.user, "guarantor_updated", guarantor)
    return guarantor


@transaction.atomic
def delete_guarantor(guarantor):
    user = guarantor.student.user
    log_action(user, "guarantor_deleted", guarantor)
    guarantor.delete()


@transaction.atomic
def create_application(student, **data):
    arrival_date = data["arrival_date"]
    end_date = data["end_date"]
    if end_date <= arrival_date:
        raise ValidationError("End date must be after arrival date.")
    application = Application.objects.create(
        student=student,
        academic_period=data.get("academic_period"),
        arrival_date=arrival_date,
        end_date=end_date,
        max_budget=data.get("max_budget"),
        preferences=data.get("preferences", ""),
        channel=data.get("channel", "online"),
        status=ApplicationStatus.DRAFT,
    )
    log_action(student.user, "application_created", application)
    return application


@transaction.atomic
def update_application(application, **data):
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError("Only draft or incomplete applications can be edited.")
    arrival_date = data.get("arrival_date", application.arrival_date)
    end_date = data.get("end_date", application.end_date)
    if end_date <= arrival_date:
        raise ValidationError("End date must be after arrival date.")
    fields = ("academic_period", "arrival_date", "end_date", "max_budget", "preferences")
    changed = []
    for field in fields:
        if field in data:
            setattr(application, field, data[field])
            changed.append(field)
    if changed:
        application.save(update_fields=changed)
    log_action(application.student.user, "application_updated", application)
    return application


@transaction.atomic
def add_application_choice(application, *, choice_rank, type, residence=None, borough=""):
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError(
            "Choices can only be added to draft or incomplete applications."
        )
    if application.choices.filter(choice_rank=choice_rank).exists():
        raise ValidationError(
            f"Choice rank {choice_rank} already exists for this application."
        )
    choice = ApplicationChoice.objects.create(
        application=application,
        choice_rank=choice_rank,
        type=type,
        residence=residence,
        borough=borough,
    )
    log_action(application.student.user, "application_choice_added", choice)
    return choice


@transaction.atomic
def remove_application_choice(choice):
    application = choice.application
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError(
            "Choices can only be removed from draft or incomplete applications."
        )
    log_action(application.student.user, "application_choice_removed", choice)
    choice.delete()


@transaction.atomic
def attach_guarantor_to_application(application, guarantor):
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError(
            "Guarantors can only be linked to draft or incomplete applications."
        )
    if guarantor.student_id != application.student_id:
        raise ValidationError("You can only link your own guarantor.")
    link, created = ApplicationGuarantor.objects.get_or_create(
        application=application, guarantor=guarantor
    )
    if not created:
        raise ValidationError("This guarantor is already linked to the application.")
    log_action(application.student.user, "application_guarantor_linked", link)
    return link


@transaction.atomic
def upload_document(
    student, *, uploaded_file, doc_type, application=None, guarantor=None
):
    if application and application.student_id != student.id:
        raise ValidationError("Invalid application for this student.")
    if application and application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError(
            "Documents can only be added to draft or incomplete applications."
        )
    if guarantor and guarantor.student_id != student.id:
        raise ValidationError("Invalid guarantor for this student.")
    if guarantor and doc_type != DocumentType.GUARANTOR_ID:
        raise ValidationError("Guarantor documents must be identity documents.")
    if doc_type == DocumentType.GUARANTOR_ID and not guarantor:
        raise ValidationError(
            "Select the guarantor this identity document belongs to."
        )
    if guarantor and application:
        if not application.guarantor_checks.filter(guarantor=guarantor).exists():
            raise ValidationError("Link this guarantor to the application first.")
    if doc_type not in DocumentType.values:
        # The completeness matrix matches on these values, so an unknown type
        # would be stored but could never satisfy a requirement.
        raise ValidationError(f"{doc_type!r} is not a supported document type.")
    _, ext = os.path.splitext(uploaded_file.name)
    safe_name = f"documents/{student.id}/{uuid.uuid4().hex}{ext.lower()}"
    stored_path = default_storage.save(safe_name, uploaded_file)
    try:
        document = Document.objects.create(
            student=student,
            application=application,
            guarantor=guarantor,
            doc_type=doc_type,
            file_path=stored_path,
            status=CheckStatus.PENDING,
        )
        log_action(student.user, "document_uploaded", document)
    except Exception:
        # Storage is outside the database transaction; remove the file if the
        # document row or its audit event fails so an orphan is not left behind.
        try:
            default_storage.delete(stored_path)
        except Exception:
            pass
        raise
    return document


def allowed_transitions(application):
    """The statuses this application may move to next."""
    return APPLICATION_TRANSITIONS.get(application.status, ())


def _status_label(status):
    return ApplicationStatus(status).label.lower()


def _is_staff_actor(actor):
    if getattr(actor, "is_superuser", False):
        return True
    role = getattr(actor, "role", None)
    return getattr(role, "name", None) in STAFF_ROLE_NAMES


def _check_actor_may_transition(application, *, target_status, actor):
    if actor is None:
        raise ValidationError("A status change must record who made it.")
    if _is_staff_actor(actor):
        return
    if target_status in STAFF_TRANSITIONS:
        raise ValidationError(
            f"Only an accommodation officer can move an application to "
            f"{_status_label(target_status)}."
        )
    if application.student.user_id != actor.pk:
        raise ValidationError("You can only change your own application.")


def _check_withdrawal_is_allowed(application):
    # A withdrawal that leaves a confirmed booking standing would strand a room
    # and an agreement; the student must cancel the booking first.
    if (
        application.status == ApplicationStatus.ACCEPTED
        and application.bookings.filter(status=BookingStatus.CONFIRMED).exists()
    ):
        raise ValidationError(
            "An accepted application cannot be withdrawn while it has a "
            "confirmed booking."
        )


@transaction.atomic
def transition_application(application, *, target_status, actor, reason=""):
    """Move an application to `target_status`, applying the P3-03 rules.

    This is the only supported way to change `Application.status`. It takes a
    row lock first, so two officers deciding the same application at the same
    moment are serialised and the second one is judged against the status the
    first one actually saved.
    """
    # `academic_period` is nullable, and PostgreSQL refuses FOR UPDATE on the
    # nullable side of an outer join, so it is not selected here.
    locked = (
        Application.objects.select_for_update()
        .select_related("student__user")
        .get(pk=application.pk)
    )
    reason = (reason or "").strip()

    if target_status not in ApplicationStatus.values:
        raise ValidationError(f"{target_status!r} is not an application status.")

    permitted = APPLICATION_TRANSITIONS[locked.status]
    if target_status not in permitted:
        if permitted:
            options = ", ".join(_status_label(status) for status in permitted)
            detail = f"it can only move to {options}"
        else:
            detail = "it is final"
        raise ValidationError(
            f"An application that is {_status_label(locked.status)} cannot "
            f"become {_status_label(target_status)}: {detail}."
        )

    _check_actor_may_transition(locked, target_status=target_status, actor=actor)

    if target_status in REASON_REQUIRED_STATUSES and not reason:
        raise ValidationError(
            f"A reason is required when moving an application to "
            f"{_status_label(target_status)}."
        )

    if target_status in COMPLETENESS_GATED_STATUSES:
        validate_application_completeness(locked, target_status=target_status)

    if target_status == ApplicationStatus.WITHDRAWN:
        _check_withdrawal_is_allowed(locked)

    changed = ["status"]
    locked.status = target_status
    if target_status == ApplicationStatus.SUBMITTED:
        locked.submitted_at = timezone.now()
        changed.append("submitted_at")
    if target_status in DECISION_STATUSES:
        locked.decided_by = actor
        locked.decided_at = timezone.now()
        changed += ["decided_by", "decided_at"]
    if reason:
        locked.decision_reason = reason
        changed.append("decision_reason")
    locked.save(update_fields=changed)

    # Audit inside the transaction: a failed audit write must not leave the
    # status change committed on its own (conventions.md, shared audit).
    log_action(actor, f"application_{target_status}", locked)

    # Notify only once the transition is actually committed, so a rollback
    # cannot tell a student about a status change that never happened.
    recipient = locked.student.user
    subject, body = _transition_notification(locked, reason=reason)
    transaction.on_commit(lambda: notify(recipient, subject, body))

    # Keep the caller's instance in step with the row we locked and saved,
    # otherwise callers keep reading the pre-transition values.
    for field in changed:
        setattr(application, field, getattr(locked, field))
    return application


def _transition_notification(application, *, reason):
    if application.status == ApplicationStatus.SUBMITTED:
        return (
            "Application submitted",
            f"Your accommodation application #{application.pk} has been submitted.",
        )
    body = f"Your application status is now: {application.get_status_display()}."
    if reason:
        body = f"{body}\n\n{reason}"
    return (f"Application #{application.pk} update", body)


def submit_application(application, *, actor=None):
    return transition_application(
        application,
        target_status=ApplicationStatus.SUBMITTED,
        actor=actor or application.student.user,
    )


def withdraw_application(application, *, actor=None):
    return transition_application(
        application,
        target_status=ApplicationStatus.WITHDRAWN,
        actor=actor or application.student.user,
    )


@transaction.atomic
def decide_application(
    application, *, staff_user, status, decision_reason="", officer_notes=""
):
    """The staff-facing wrapper: a transition plus the officer's private notes."""
    transition_application(
        application,
        target_status=status,
        actor=staff_user,
        reason=decision_reason,
    )
    if officer_notes != application.officer_notes:
        application.officer_notes = officer_notes
        application.save(update_fields=["officer_notes"])
    return application


# --------------------------------------------------------------------------
# Document and guarantor check transitions (P3-03).
#
# `pending` and `more_info` are undecided states; `accepted` and `rejected`
# are decided. An officer may correct a decision, but a decided check cannot
# drop back to undecided -- the student uploads a replacement instead, which
# arrives as a new pending document.
# --------------------------------------------------------------------------
CHECK_TRANSITIONS = {
    CheckStatus.PENDING: (
        CheckStatus.MORE_INFO,
        CheckStatus.ACCEPTED,
        CheckStatus.REJECTED,
    ),
    CheckStatus.MORE_INFO: (
        CheckStatus.PENDING,
        CheckStatus.ACCEPTED,
        CheckStatus.REJECTED,
    ),
    CheckStatus.ACCEPTED: (CheckStatus.REJECTED,),
    CheckStatus.REJECTED: (CheckStatus.ACCEPTED,),
}


def _check_transition_is_allowed(current, target, *, subject):
    if target not in CheckStatus.values:
        raise ValidationError(f"Invalid {subject} check status.")
    permitted = CHECK_TRANSITIONS[current]
    if target not in permitted:
        options = ", ".join(CheckStatus(status).label.lower() for status in permitted)
        raise ValidationError(
            f"A {subject} marked {CheckStatus(current).label.lower()} can only "
            f"move to {options}."
        )


@transaction.atomic
def review_document(document, *, staff_user, status):
    _check_transition_is_allowed(document.status, status, subject="document")
    document.status = status
    document.save(update_fields=["status"])
    log_action(staff_user, f"document_{status}", document)
    return document


@transaction.atomic
def review_application_guarantor(link, *, staff_user, status, note=""):
    _check_transition_is_allowed(link.status, status, subject="guarantor")
    link.status = status
    link.note = note
    link.reviewed_by = staff_user
    link.reviewed_at = timezone.now()
    link.save(update_fields=["status", "note", "reviewed_by", "reviewed_at"])
    log_action(staff_user, f"application_guarantor_{status}", link)
    return link
