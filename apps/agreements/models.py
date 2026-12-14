from django.conf import settings
from django.db import models
from django.db.models import F, Q


class AgreementStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SENT = "sent", "Sent"
    ACCEPTED = "accepted", "Accepted"
    ACTIVE = "active", "Active"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class BillingUnit(models.TextChoices):
    WEEK = "week", "Week"
    MONTH = "month", "Month"


class InspectionKind(models.TextChoices):
    CHECK_IN = "check_in", "Check-in"
    CHECK_OUT = "check_out", "Check-out"


class ItemCondition(models.TextChoices):
    GOOD = "good", "Good"
    WORN = "worn", "Worn"
    DAMAGED = "damaged", "Damaged"
    MISSING = "missing", "Missing"


class Agreement(models.Model):
    booking = models.ForeignKey(
        "bookings.Booking", on_delete=models.PROTECT, related_name="agreements"
    )
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=20,
        choices=AgreementStatus.choices,
        default=AgreementStatus.DRAFT,
    )
    rent_amount = models.DecimalField(max_digits=10, decimal_places=2)
    billing_unit = models.CharField(max_length=10, choices=BillingUnit.choices)
    deposit_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    included_services = models.TextField(blank=True)
    residence_rules = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("booking", "version"), name="unique_agreement_version"
            ),
            models.CheckConstraint(
                condition=Q(rent_amount__gte=0), name="agreement_rent_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(status__in=AgreementStatus.values),
                name="agreement_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(billing_unit__in=BillingUnit.values),
                name="agreement_billing_unit_valid",
            ),
        ]

    def __str__(self):
        return f"Agreement {self.booking_id} v{self.version}"


class AgreementOccupant(models.Model):
    agreement = models.ForeignKey(
        Agreement, on_delete=models.CASCADE, related_name="occupants"
    )
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="agreements"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("agreement", "student"),
                name="unique_student_per_agreement",
            )
        ]

    def __str__(self):
        return f"{self.student} on {self.agreement}"


class RightToRentCheck(models.Model):
    agreement = models.ForeignKey(
        Agreement, on_delete=models.CASCADE, related_name="right_to_rent_checks"
    )
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="rent_checks"
    )
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="right_to_rent_checks",
        null=True,
        blank=True,
    )
    check_date = models.DateField()
    method = models.CharField(max_length=100, blank=True)
    result = models.CharField(max_length=100, blank=True)
    evidence = models.ForeignKey(
        "students.Document",
        on_delete=models.SET_NULL,
        related_name="right_to_rent_checks",
        null=True,
        blank=True,
    )

    def __str__(self):
        return f"Right-to-rent check for {self.student}"


class Inspection(models.Model):
    booking = models.ForeignKey(
        "bookings.Booking", on_delete=models.CASCADE, related_name="inspections"
    )
    kind = models.CharField(max_length=10, choices=InspectionKind.choices)
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="inspections",
        null=True,
        blank=True,
    )
    inspected_at = models.DateTimeField(null=True, blank=True)
    keys_count = models.PositiveIntegerField(null=True, blank=True)
    access_card_ref = models.CharField(max_length=100, blank=True)
    instructions = models.TextField(blank=True)
    comments = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("booking", "kind"), name="unique_inspection_kind_per_booking"
            )
        ]

    def __str__(self):
        return f"{self.kind} inspection for {self.booking}"


class InspectionItem(models.Model):
    inspection = models.ForeignKey(
        Inspection, on_delete=models.CASCADE, related_name="items"
    )
    item_name = models.CharField(max_length=100)
    item_condition = models.CharField(max_length=20, choices=ItemCondition.choices)
    comment = models.TextField(blank=True)
    photo_path = models.CharField(max_length=500, blank=True)

    def __str__(self):
        return f"{self.item_name}: {self.item_condition}"