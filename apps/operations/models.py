from django.conf import settings
from django.db import models
from django.db.models import Q


class UrgencyLevel(models.TextChoices):
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    EMERGENCY = "emergency", "Emergency"


class RequestStatus(models.TextChoices):
    NEW = "new", "New"
    TO_ASSESS = "to_assess", "To assess"
    SCHEDULED = "scheduled", "Scheduled"
    IN_PROGRESS = "in_progress", "In progress"
    WAITING = "waiting", "Waiting"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"
    REJECTED = "rejected", "Rejected"


class IncidentCategory(models.Model):
    name = models.CharField(max_length=100)
    target_hours = models.PositiveIntegerField()

    def __str__(self):
        return self.name


class MaintenanceRequest(models.Model):
    request_number = models.CharField(max_length=50, unique=True)
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="maintenance_requests"
    )
    residence = models.ForeignKey(
        "properties.Residence",
        on_delete=models.PROTECT,
        related_name="maintenance_requests",
    )
    accommodation = models.ForeignKey(
        "properties.Accommodation",
        on_delete=models.PROTECT,
        related_name="maintenance_requests",
        null=True,
        blank=True,
    )
    shared_facility = models.ForeignKey(
        "properties.SharedFacility",
        on_delete=models.PROTECT,
        related_name="maintenance_requests",
        null=True,
        blank=True,
    )
    category = models.ForeignKey(
        IncidentCategory, on_delete=models.PROTECT, related_name="requests"
    )
    description = models.TextField()
    urgency = models.CharField(max_length=20, choices=UrgencyLevel.choices)
    photo_path = models.CharField(max_length=500, blank=True)
    status = models.CharField(
        max_length=20, choices=RequestStatus.choices, default=RequestStatus.NEW
    )
    # Staff working notes: contractor access details, resident call-backs. Kept
    # apart from `description`, which is the resident's own account of the fault
    # and has to survive triage unedited. Never rendered on a student-facing page.
    internal_triage_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    student_confirmed = models.BooleanField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=("residence", "status", "created_at"),
                name="maint_res_status_created_idx",
            ),
            models.Index(
                fields=("urgency", "created_at"), name="maint_urgency_created_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(rating__isnull=True) | Q(rating__range=(1, 5)),
                name="maintenance_rating_1_to_5",
            ),
            models.CheckConstraint(
                condition=Q(urgency__in=UrgencyLevel.values),
                name="maintenance_urgency_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=RequestStatus.values),
                name="maintenance_status_valid",
            ),
        ]

    def __str__(self):
        return self.request_number


class WorkOrder(models.Model):
    request = models.ForeignKey(
        MaintenanceRequest, on_delete=models.CASCADE, related_name="work_orders"
    )
    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_work_orders",
        null=True,
        blank=True,
    )
    external_provider = models.CharField(max_length=200, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    diagnosis = models.TextField(blank=True)
    work_done = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    observations = models.TextField(blank=True)

    def __str__(self):
        return f"Work order for {self.request}"


class ComplaintType(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Complaint(models.Model):
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="complaints"
    )
    residence = models.ForeignKey(
        "properties.Residence", on_delete=models.PROTECT, related_name="complaints"
    )
    type = models.ForeignKey(
        ComplaintType, on_delete=models.PROTECT, related_name="complaints"
    )
    description = models.TextField()
    status = models.CharField(
        max_length=20, choices=RequestStatus.choices, default=RequestStatus.NEW
    )
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="handled_complaints",
        null=True,
        blank=True,
    )
    response = models.TextField(blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=("residence", "status", "created_at"),
                name="compl_res_status_created_idx",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(rating__isnull=True) | Q(rating__range=(1, 5)),
                name="complaint_rating_1_to_5",
            ),
            models.CheckConstraint(
                condition=Q(status__in=RequestStatus.values),
                name="complaint_status_valid",
            ),
        ]

    def __str__(self):
        return f"Complaint {self.pk} by {self.student}"


class Message(models.Model):
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="sent_messages",
        null=True,
        blank=True,
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_messages",
    )
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.subject or f"Message {self.pk}"


class Favourite(models.Model):
    pk = models.CompositePrimaryKey("user", "feature_key")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favourites"
    )
    feature_key = models.CharField(max_length=100)
    position = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.user}: {self.feature_key}"


class AuditLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="audit_entries",
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=100)
    entity = models.CharField(max_length=100)
    entity_id = models.PositiveBigIntegerField(null=True, blank=True)
    details = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("entity", "entity_id"), name="audit_entity_id_idx"),
            models.Index(fields=("created_at",), name="audit_created_idx"),
        ]

    def __str__(self):
        return f"{self.action}: {self.entity} {self.entity_id}"