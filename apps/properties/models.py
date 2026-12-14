from django.conf import settings
from django.db import models
from django.db.models import F, Q


class UnitStatus(models.TextChoices):
    AVAILABLE = "available", "Available"
    RESERVED = "reserved", "Reserved"
    OCCUPIED = "occupied", "Occupied"
    BEING_PREPARED = "being_prepared", "Being prepared"
    MAINTENANCE = "maintenance", "Maintenance"
    UNAVAILABLE = "unavailable", "Unavailable"


class GuarantorPolicy(models.TextChoices):
    MANDATORY = "mandatory", "Mandatory"
    OPTIONAL = "optional", "Optional"
    NOT_REQUIRED = "not_required", "Not required"


class PeriodUnit(models.TextChoices):
    WEEK = "week", "Week"
    MONTH = "month", "Month"


class Residence(models.Model):
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=500)
    borough = models.CharField(max_length=100)
    postcode = models.CharField(max_length=20)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="managed_residences",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Building(models.Model):
    residence = models.ForeignKey(
        Residence, on_delete=models.CASCADE, related_name="buildings"
    )
    name = models.CharField(max_length=200)

    def __str__(self):
        return f"{self.residence}: {self.name}"


class Floor(models.Model):
    building = models.ForeignKey(
        Building, on_delete=models.CASCADE, related_name="floors"
    )
    floor_number = models.IntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("building", "floor_number"), name="unique_floor_per_building"
            )
        ]

    def __str__(self):
        return f"{self.building}, floor {self.floor_number}"


class Flat(models.Model):
    floor = models.ForeignKey(Floor, on_delete=models.CASCADE, related_name="flats")
    flat_number = models.CharField(max_length=30)

    def __str__(self):
        return f"{self.floor}, flat {self.flat_number}"


class AccommodationType(models.Model):
    name = models.CharField(max_length=100)
    capacity = models.PositiveIntegerField()
    indicative_area = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    private_bathroom = models.BooleanField(null=True, blank=True)
    furniture = models.TextField(blank=True)
    is_accessible = models.BooleanField(null=True, blank=True)
    included_services = models.TextField(blank=True)
    guarantor_rule = models.CharField(
        max_length=20,
        choices=GuarantorPolicy.choices,
        default=GuarantorPolicy.OPTIONAL,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(guarantor_rule__in=GuarantorPolicy.values),
                name="accommodation_type_guarantor_policy_valid",
            )
        ]

    def __str__(self):
        return self.name


class Accommodation(models.Model):
    code = models.CharField(max_length=50, unique=True)
    floor = models.ForeignKey(
        Floor, on_delete=models.PROTECT, related_name="accommodations"
    )
    flat = models.ForeignKey(
        Flat,
        on_delete=models.SET_NULL,
        related_name="accommodations",
        null=True,
        blank=True,
    )
    type = models.ForeignKey(
        AccommodationType, on_delete=models.PROTECT, related_name="accommodations"
    )
    room_number = models.CharField(max_length=30)
    capacity = models.PositiveIntegerField()
    area = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    private_bathroom = models.BooleanField(null=True, blank=True)
    furniture = models.TextField(blank=True)
    is_accessible = models.BooleanField(null=True, blank=True)
    description = models.TextField(blank=True)
    reference_weekly_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    available_from = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=UnitStatus.choices, default=UnitStatus.AVAILABLE
    )
    facilities = models.ManyToManyField(
        "Facility", through="AccommodationFacility", related_name="accommodations"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=UnitStatus.values),
                name="accommodation_status_valid",
            )
        ]

    def __str__(self):
        return f"{self.code} ({self.room_number})"


class AccommodationPhoto(models.Model):
    accommodation = models.ForeignKey(
        Accommodation, on_delete=models.CASCADE, related_name="photos"
    )
    file_path = models.CharField(max_length=500)

    def __str__(self):
        return f"Photo for {self.accommodation}"


class Facility(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class AccommodationFacility(models.Model):
    accommodation = models.ForeignKey(
        Accommodation, on_delete=models.CASCADE, related_name="facility_links"
    )
    facility = models.ForeignKey(
        Facility, on_delete=models.CASCADE, related_name="accommodation_links"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("accommodation", "facility"),
                name="unique_facility_per_accommodation",
            )
        ]

    def __str__(self):
        return f"{self.accommodation}: {self.facility}"


class SharedFacility(models.Model):
    residence = models.ForeignKey(
        Residence, on_delete=models.CASCADE, related_name="shared_facilities"
    )
    facility = models.ForeignKey(
        Facility, on_delete=models.PROTECT, related_name="shared_facilities"
    )
    name = models.CharField(max_length=100)
    is_bookable = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.residence}: {self.name}"


class FacilityBooking(models.Model):
    shared_facility = models.ForeignKey(
        SharedFacility, on_delete=models.PROTECT, related_name="bookings"
    )
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="facility_bookings"
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    is_cancelled = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")),
                name="facility_booking_end_after_start",
            )
        ]

    def __str__(self):
        return f"{self.shared_facility} booking for {self.student}"


class Rate(models.Model):
    residence = models.ForeignKey(
        Residence, on_delete=models.CASCADE, related_name="rates"
    )
    type = models.ForeignKey(
        AccommodationType, on_delete=models.PROTECT, related_name="rates"
    )
    academic_period = models.ForeignKey(
        "students.AcademicPeriod",
        on_delete=models.SET_NULL,
        related_name="rates",
        null=True,
        blank=True,
    )
    unit = models.CharField(max_length=10, choices=PeriodUnit.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    deposit_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    valid_from = models.DateField()
    valid_to = models.DateField()
    bills_included = models.BooleanField(null=True, blank=True)
    included_bills = models.CharField(max_length=500, blank=True)
    discount_percent = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    conditions = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(valid_to__gte=F("valid_from")),
                name="rate_valid_to_on_or_after_valid_from",
            ),
            models.CheckConstraint(
                condition=Q(amount__gte=0), name="rate_amount_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(unit__in=PeriodUnit.values),
                name="rate_period_unit_valid",
            ),
        ]

    def __str__(self):
        return f"{self.residence} {self.type}: {self.amount}/{self.unit}"


class Unavailability(models.Model):
    accommodation = models.ForeignKey(
        Accommodation, on_delete=models.CASCADE, related_name="unavailabilities"
    )
    request = models.ForeignKey(
        "operations.MaintenanceRequest",
        on_delete=models.SET_NULL,
        related_name="unavailabilities",
        null=True,
        blank=True,
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="unavailability_end_on_or_after_start",
            )
        ]

    def __str__(self):
        return f"{self.accommodation} unavailable from {self.start_date}"


class StatusHistory(models.Model):
    accommodation = models.ForeignKey(
        Accommodation, on_delete=models.CASCADE, related_name="status_history"
    )
    status = models.CharField(max_length=20, choices=UnitStatus.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="accommodation_status_changes",
        null=True,
        blank=True,
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=UnitStatus.values),
                name="status_history_status_valid",
            )
        ]

    def __str__(self):
        return f"{self.accommodation}: {self.status}"
