import os
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.services import log_action, notify

from .models import (
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    CheckStatus,
    Document,
    Guarantor,
    Student,
)


STUDENT_ROLE_NAME = "student"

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

STAFF_DECISION_STATUSES = (
    ApplicationStatus.UNDER_REVIEW,
    ApplicationStatus.INCOMPLETE,
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WAIT_LISTED,
)


import os
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.services import log_action, notify

from .models import (
    Application,
    ApplicationChoice,
    ApplicationGuarantor,
    ApplicationStatus,
    CheckStatus,
    Document,
    Guarantor,
    Student,
)


STUDENT_ROLE_NAME = "student"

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

STAFF_DECISION_STATUSES = (
    ApplicationStatus.UNDER_REVIEW,
    ApplicationStatus.INCOMPLETE,
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WAIT_LISTED,
)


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


def create_guarantor(student, **data):
    cleaned = {field: data.get(field, "") for field in GUARANTOR_FIELDS}
    guarantor = Guarantor.objects.create(student=student, **cleaned)
    log_action(student.user, "guarantor_created", guarantor)
    return guarantor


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


def delete_guarantor(guarantor):
    user = guarantor.student.user
    log_action(user, "guarantor_deleted", guarantor)
    guarantor.delete()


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


def remove_application_choice(choice):
    application = choice.application
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError(
            "Choices can only be removed from draft or incomplete applications."
        )
    log_action(application.student.user, "application_choice_removed", choice)
    choice.delete()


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


def upload_document(
    student, *, uploaded_file, doc_type, application=None, guarantor=None
):
    if application and application.student_id != student.id:
        raise ValidationError("Invalid application for this student.")
    if guarantor and guarantor.student_id != student.id:
        raise ValidationError("Invalid guarantor for this student.")
    _, ext = os.path.splitext(uploaded_file.name)
    safe_name = f"documents/{student.id}/{uuid.uuid4().hex}{ext.lower()}"
    stored_path = default_storage.save(safe_name, uploaded_file)
    document = Document.objects.create(
        student=student,
        application=application,
        guarantor=guarantor,
        doc_type=doc_type,
        file_path=stored_path,
        status=CheckStatus.PENDING,
    )
    log_action(student.user, "document_uploaded", document)
    return document


def submit_application(application):
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError("Only draft or incomplete applications can be submitted.")
    if not application.choices.exists():
        raise ValidationError("Add at least one accommodation choice before submitting.")
    application.status = ApplicationStatus.SUBMITTED
    application.submitted_at = timezone.now()
    application.save(update_fields=["status", "submitted_at"])
    log_action(application.student.user, "application_submitted", application)
    notify(
        application.student.user,
        "Application submitted",
        f"Your accommodation application #{application.pk} has been submitted.",
    )
    return application


def withdraw_application(application):
    if application.status in (ApplicationStatus.WITHDRAWN, ApplicationStatus.REJECTED):
        raise ValidationError("This application cannot be withdrawn.")
    application.status = ApplicationStatus.WITHDRAWN
    application.save(update_fields=["status"])
    log_action(application.student.user, "application_withdrawn", application)
    return application


def decide_application(
    application, *, staff_user, status, decision_reason="", officer_notes=""
):
    if status not in STAFF_DECISION_STATUSES:
        raise ValidationError("Invalid decision status.")
    application.status = status
    application.decision_reason = decision_reason
    application.officer_notes = officer_notes
    application.decided_by = staff_user
    application.decided_at = timezone.now()
    application.save(
        update_fields=[
            "status",
            "decision_reason",
            "officer_notes",
            "decided_by",
            "decided_at",
        ]
    )
    log_action(staff_user, f"application_{status}", application)
    notify(
        application.student.user,
        f"Application #{application.pk} update",
        f"Your application status is now: {application.get_status_display()}.",
    )
    return application


def review_document(document, *, staff_user, status):
    if status not in CheckStatus.values:
        raise ValidationError("Invalid document check status.")
    document.status = status
    document.save(update_fields=["status"])
    log_action(staff_user, f"document_{status}", document)
    return document


def review_application_guarantor(link, *, staff_user, status, note=""):
    if status not in CheckStatus.values:
        raise ValidationError("Invalid guarantor check status.")
    link.status = status
    link.note = note
    link.reviewed_by = staff_user
    link.reviewed_at = timezone.now()
    link.save(update_fields=["status", "note", "reviewed_by", "reviewed_at"])
    log_action(staff_user, f"application_guarantor_{status}", link)
    return link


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


def create_guarantor(student, **data):
    cleaned = {field: data.get(field, "") for field in GUARANTOR_FIELDS}
    guarantor = Guarantor.objects.create(student=student, **cleaned)
    log_action(student.user, "guarantor_created", guarantor)
    return guarantor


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


def delete_guarantor(guarantor):
    user = guarantor.student.user
    log_action(user, "guarantor_deleted", guarantor)
    guarantor.delete()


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


def remove_application_choice(choice):
    application = choice.application
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError(
            "Choices can only be removed from draft or incomplete applications."
        )
    log_action(application.student.user, "application_choice_removed", choice)
    choice.delete()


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


def upload_document(
    student, *, uploaded_file, doc_type, application=None, guarantor=None
):
    if application and application.student_id != student.id:
        raise ValidationError("Invalid application for this student.")
    if guarantor and guarantor.student_id != student.id:
        raise ValidationError("Invalid guarantor for this student.")
    _, ext = os.path.splitext(uploaded_file.name)
    safe_name = f"documents/{student.id}/{uuid.uuid4().hex}{ext.lower()}"
    stored_path = default_storage.save(safe_name, uploaded_file)
    document = Document.objects.create(
        student=student,
        application=application,
        guarantor=guarantor,
        doc_type=doc_type,
        file_path=stored_path,
        status=CheckStatus.PENDING,
    )
    log_action(student.user, "document_uploaded", document)
    return document


def submit_application(application):
    if application.status not in EDITABLE_APPLICATION_STATUSES:
        raise ValidationError("Only draft or incomplete applications can be submitted.")
    if not application.choices.exists():
        raise ValidationError("Add at least one accommodation choice before submitting.")
    application.status = ApplicationStatus.SUBMITTED
    application.submitted_at = timezone.now()
    application.save(update_fields=["status", "submitted_at"])
    log_action(application.student.user, "application_submitted", application)
    notify(
        application.student.user,
        "Application submitted",
        f"Your accommodation application #{application.pk} has been submitted.",
    )
    return application


def withdraw_application(application):
    if application.status in (ApplicationStatus.WITHDRAWN, ApplicationStatus.REJECTED):
        raise ValidationError("This application cannot be withdrawn.")
    application.status = ApplicationStatus.WITHDRAWN
    application.save(update_fields=["status"])
    log_action(application.student.user, "application_withdrawn", application)
    return application


def decide_application(
    application, *, staff_user, status, decision_reason="", officer_notes=""
):
    if status not in STAFF_DECISION_STATUSES:
        raise ValidationError("Invalid decision status.")
    application.status = status
    application.decision_reason = decision_reason
    application.officer_notes = officer_notes
    application.decided_by = staff_user
    application.decided_at = timezone.now()
    application.save(
        update_fields=[
            "status",
            "decision_reason",
            "officer_notes",
            "decided_by",
            "decided_at",
        ]
    )
    log_action(staff_user, f"application_{status}", application)
    notify(
        application.student.user,
        f"Application #{application.pk} update",
        f"Your application status is now: {application.get_status_display()}.",
    )
    return application


def review_document(document, *, staff_user, status):
    if status not in CheckStatus.values:
        raise ValidationError("Invalid document check status.")
    document.status = status
    document.save(update_fields=["status"])
    log_action(staff_user, f"document_{status}", document)
    return document


def review_application_guarantor(link, *, staff_user, status, note=""):
    if status not in CheckStatus.values:
        raise ValidationError("Invalid guarantor check status.")
    link.status = status
    link.note = note
    link.reviewed_by = staff_user
    link.reviewed_at = timezone.now()
    link.save(update_fields=["status", "note", "reviewed_by", "reviewed_at"])
    log_action(staff_user, f"application_guarantor_{status}", link)
    return link
