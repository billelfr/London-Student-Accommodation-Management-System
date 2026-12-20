from django.conf import settings
from django.db import models
from django.db.models import F, Q


class ApplicationStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    INCOMPLETE = "incomplete", "Incomplete"
    UNDER_REVIEW = "under_review", "Under review"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    WAIT_LISTED = "wait_listed", "Wait-listed"
    WITHDRAWN = "withdrawn", "Withdrawn"


class CheckStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    MORE_INFO = "more_info", "More information required"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


class DocumentType(models.TextChoices):
    """The supporting documents the completeness matrix can reason about.

    `doc_type` used to be free text, which made the document rules in
    `services.APPLICATION_COMPLETENESS` unenforceable: "Passport", "passport"
    and "passeport" are three different requirements to a string comparison.
    """

    PASSPORT = "passport", "Passport or national ID"
    VISA = "visa", "Visa or immigration permission"
    PROOF_OF_ENROLMENT = "proof_of_enrolment", "Proof of enrolment"
    PROOF_OF_FUNDS = "proof_of_funds", "Proof of funds"
    GUARANTOR_ID = "guarantor_id", "Guarantor identity document"
    GUARANTOR_INCOME = "guarantor_income", "Guarantor proof of income"
    OTHER = "other", "Other supporting document"


class University(models.Model):
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=500, blank=True)
    website = models.URLField(blank=True)

    def __str__(self):
        return self.name


class AcademicPeriod(models.Model):
    name = models.CharField(max_length=100)
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="academic_period_end_on_or_after_start",
            )
        ]

    def __str__(self):
        return self.name


class Student(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student"
    )
    university = models.ForeignKey(
        University,
        on_delete=models.SET_NULL,
        related_name="students",
        null=True,
        blank=True,
    )
    academic_period = models.ForeignKey(
        AcademicPeriod,
        on_delete=models.SET_NULL,
        related_name="students",
        null=True,
        blank=True,
    )
    current_address = models.CharField(max_length=500, blank=True)
    student_number = models.CharField(max_length=100, blank=True)
    course = models.CharField(max_length=200, blank=True)
    study_level = models.CharField(max_length=100, blank=True)
    course_start_date = models.DateField(null=True, blank=True)
    intended_arrival_date = models.DateField(null=True, blank=True)
    emergency_name = models.CharField(max_length=200, blank=True)
    emergency_phone = models.CharField(max_length=30, blank=True)
    emergency_relation = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return str(self.user)


class Guarantor(models.Model):
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="guarantors"
    )
    full_name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=500, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)

    def __str__(self):
        return self.full_name


class Application(models.Model):
    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="applications"
    )
    academic_period = models.ForeignKey(
        AcademicPeriod,
        on_delete=models.SET_NULL,
        related_name="applications",
        null=True,
        blank=True,
    )
    arrival_date = models.DateField()
    end_date = models.DateField()
    max_budget = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    preferences = models.TextField(blank=True)
    channel = models.CharField(max_length=30, blank=True)
    status = models.CharField(
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.DRAFT,
    )
    officer_notes = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="decided_applications",
        null=True,
        blank=True,
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gt=F("arrival_date")),
                name="application_end_after_arrival",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ApplicationStatus.values),
                name="application_status_valid",
            ),
        ]

    def __str__(self):
        return f"Application {self.pk} by {self.student}"


class ApplicationChoice(models.Model):
    application = models.ForeignKey(
        Application, on_delete=models.CASCADE, related_name="choices"
    )
    choice_rank = models.PositiveIntegerField()
    type = models.ForeignKey(
        "properties.AccommodationType",
        on_delete=models.PROTECT,
        related_name="application_choices",
    )
    residence = models.ForeignKey(
        "properties.Residence",
        on_delete=models.SET_NULL,
        related_name="application_choices",
        null=True,
        blank=True,
    )
    borough = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("application", "choice_rank"),
                name="unique_application_choice_rank",
            )
        ]

    def __str__(self):
        return f"Choice {self.choice_rank} for {self.application}"


class ApplicationGuarantor(models.Model):
    application = models.ForeignKey(
        Application, on_delete=models.CASCADE, related_name="guarantor_checks"
    )
    guarantor = models.ForeignKey(
        Guarantor, on_delete=models.CASCADE, related_name="application_checks"
    )
    status = models.CharField(
        max_length=20, choices=CheckStatus.choices, default=CheckStatus.PENDING
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="reviewed_guarantor_checks",
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("application", "guarantor"),
                name="unique_guarantor_per_application",
            ),
            models.CheckConstraint(
                condition=Q(status__in=CheckStatus.values),
                name="application_guarantor_status_valid",
            ),
        ]

    def __str__(self):
        return f"{self.guarantor} for {self.application}"


class Document(models.Model):
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="documents"
    )
    application = models.ForeignKey(
        Application,
        on_delete=models.SET_NULL,
        related_name="documents",
        null=True,
        blank=True,
    )
    guarantor = models.ForeignKey(
        Guarantor,
        on_delete=models.SET_NULL,
        related_name="documents",
        null=True,
        blank=True,
    )
    doc_type = models.CharField(max_length=100, choices=DocumentType.choices)
    file_path = models.CharField(max_length=500)
    status = models.CharField(
        max_length=20, choices=CheckStatus.choices, default=CheckStatus.PENDING
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=CheckStatus.values),
                name="document_check_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(doc_type__in=DocumentType.values),
                name="document_doc_type_valid",
            ),
        ]

    def __str__(self):
        return f"{self.doc_type} for {self.student}"
